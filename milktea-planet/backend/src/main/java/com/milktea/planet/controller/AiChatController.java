package com.milktea.planet.controller;

import com.milktea.planet.client.RagStreamClient;
import com.milktea.planet.common.Result;
import com.milktea.planet.dto.AiChatRequest;
import com.milktea.planet.dto.AiChatResponse;
import com.milktea.planet.dto.AiFeedbackRequest;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.service.AiResilienceService;
import com.milktea.planet.service.ChatHistoryService;
import com.milktea.planet.service.FeedbackService;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.http.MediaType;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.List;

@RestController
@RequestMapping("/api/ai")
public class AiChatController {

    private static final Logger log = LoggerFactory.getLogger(AiChatController.class);
    private static final int RATE_LIMIT_PER_MINUTE = 10;
    /** 原子 INCR + 首次 EXPIRE，避免并发下 key 永不过期 */
    private static final DefaultRedisScript<Long> RATE_LIMIT_SCRIPT = new DefaultRedisScript<>(
            "local c = redis.call('INCR', KEYS[1]); "
                    + "if c == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end; "
                    + "return c",
            Long.class);

    private final AiResilienceService aiResilienceService;
    private final RagStreamClient ragStreamClient;
    private final StringRedisTemplate redis;
    private final ChatHistoryService chatHistoryService;
    private final FeedbackService feedbackService;
    private final ThreadPoolTaskExecutor streamingExecutor;

    public AiChatController(AiResilienceService aiResilienceService,
                            RagStreamClient ragStreamClient,
                            StringRedisTemplate redis,
                            ChatHistoryService chatHistoryService,
                            FeedbackService feedbackService,
                            @Qualifier("streamingExecutor") ThreadPoolTaskExecutor streamingExecutor) {
        this.aiResilienceService = aiResilienceService;
        this.ragStreamClient = ragStreamClient;
        this.redis = redis;
        this.chatHistoryService = chatHistoryService;
        this.feedbackService = feedbackService;
        this.streamingExecutor = streamingExecutor;
    }

    @PostMapping("/chat")
    public Result<AiChatResponse> chat(@Valid @RequestBody AiChatRequest request,
                                       @AuthenticationPrincipal Long memberId) {
        checkRateLimit(memberId);
        String question = request.question().trim();
        long start = System.currentTimeMillis();
        AiChatResponse resp = aiResilienceService.chat(memberId, question, request.sessionId());
        long cost = System.currentTimeMillis() - start;
        Long historyId = chatHistoryService.record(memberId, question, resp.answer(),
                resp.hit(), resp.degraded(), cost);
        return Result.success(resp.withHistoryId(historyId));
    }

    /**
     * SSE 流式问答。同时兼容前端传 sessionId 与 session_id（历史参数名），避免多轮会话 ID 丢失。
     * 聊天记录与 historyId 由 RagStreamClient 在收到 Python done 事件时落库并注入响应。
     * 注意：不声明 produces，SseEmitter 会由 Spring 自动设置 text/event-stream；
     * 这样参数校验/限流/线程池拒绝抛 BusinessException 时 GlobalExceptionHandler 才能正常返回 JSON。
     */
    @GetMapping("/chat/stream")
    public SseEmitter streamChat(@RequestParam String question,
                                 @RequestParam(required = false) String sessionId,
                                 @RequestParam(name = "session_id", required = false) String sessionIdSnake,
                                 @AuthenticationPrincipal Long memberId,
                                 HttpServletResponse response) {
        if (question == null || question.isBlank() || question.length() > 500) {
            throw new BusinessException(400, "问题不能为空且最多 500 字");
        }
        String resolvedSessionId = firstNonBlank(sessionId, sessionIdSnake);
        if (resolvedSessionId != null && resolvedSessionId.length() > 64) {
            throw new BusinessException(400, "会话 ID 最多 64 个字符");
        }
        checkRateLimit(memberId);
        SseEmitter emitter = new SseEmitter(60_000L);
        String trimmedQuestion = question.trim();
        try {
            streamingExecutor.execute(() ->
                    ragStreamClient.streamChat(memberId, trimmedQuestion, resolvedSessionId, emitter));
        } catch (TaskRejectedException e) {
            log.warn("流式线程池繁忙，拒绝新任务：{}", e.getMessage());
            throw new BusinessException(503, "AI 客服当前繁忙，请稍后再试");
        }
        // 正常流式路径显式声明 SSE 响应类型（异常路径不经此处，GlobalExceptionHandler 可正常写 JSON）
        response.setContentType(MediaType.TEXT_EVENT_STREAM_VALUE);
        response.setHeader("X-Accel-Buffering", "no");
        return emitter;
    }

    /** 用户反馈 👍/👎（第 30 课）：关联 chat_history，幂等 upsert，并计入 Micrometer 指标 */
    @PostMapping("/feedback")
    public Result<Void> feedback(@Valid @RequestBody AiFeedbackRequest request,
                                 @AuthenticationPrincipal Long memberId) {
        feedbackService.submit(memberId, request);
        return Result.success();
    }

    private String firstNonBlank(String a, String b) {
        if (a != null && !a.isBlank()) {
            return a.trim();
        }
        if (b != null && !b.isBlank()) {
            return b.trim();
        }
        return null;
    }

    private void checkRateLimit(Long memberId) {
        try {
            String window = String.valueOf(System.currentTimeMillis() / 60_000);
            String rateKey = "milktea:ratelimit:ai:chat:" + memberId + ":" + window;
            Long count = redis.execute(RATE_LIMIT_SCRIPT, List.of(rateKey), "70");
            if (count != null && count > RATE_LIMIT_PER_MINUTE) {
                throw new BusinessException(429, "提问太频繁啦，请稍后再试～");
            }
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            log.warn("Redis 限流不可用，跳过限流：{}", e.getMessage());
        }
    }
}
