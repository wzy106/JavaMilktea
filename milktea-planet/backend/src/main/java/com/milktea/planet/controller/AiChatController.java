package com.milktea.planet.controller;

import com.milktea.planet.client.RagStreamClient;
import com.milktea.planet.common.Result;
import com.milktea.planet.dto.AiChatRequest;
import com.milktea.planet.dto.AiChatResponse;
import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.ChatHistoryMapper;
import com.milktea.planet.service.AiResilienceService;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.redis.core.StringRedisTemplate;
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

import java.time.Duration;

@RestController
@RequestMapping("/api/ai")
public class AiChatController {

    private static final Logger log = LoggerFactory.getLogger(AiChatController.class);
    private static final int RATE_LIMIT_PER_MINUTE = 10;

    private final AiResilienceService aiResilienceService;
    private final RagStreamClient ragStreamClient;
    private final StringRedisTemplate redis;
    private final ChatHistoryMapper chatHistoryMapper;
    private final ThreadPoolTaskExecutor streamingExecutor;

    public AiChatController(AiResilienceService aiResilienceService,
                            RagStreamClient ragStreamClient,
                            StringRedisTemplate redis,
                            ChatHistoryMapper chatHistoryMapper,
                            @Qualifier("streamingExecutor") ThreadPoolTaskExecutor streamingExecutor) {
        this.aiResilienceService = aiResilienceService;
        this.ragStreamClient = ragStreamClient;
        this.redis = redis;
        this.chatHistoryMapper = chatHistoryMapper;
        this.streamingExecutor = streamingExecutor;
    }

    @PostMapping("/chat")
    public Result<AiChatResponse> chat(@Valid @RequestBody AiChatRequest request,
                                       @AuthenticationPrincipal Long memberId) {
        checkRateLimit(memberId);
        long start = System.currentTimeMillis();
        AiChatResponse resp = aiResilienceService.chat(memberId, request.question().trim(), request.sessionId());
        long cost = System.currentTimeMillis() - start;
        saveHistory(memberId, request.question().trim(), resp, cost);
        return Result.success(resp);
    }

    @GetMapping(value = "/chat/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamChat(@RequestParam String question,
                                 @RequestParam(required = false) String sessionId,
                                 @AuthenticationPrincipal Long memberId,
                                 HttpServletResponse response) {
        if (question == null || question.isBlank() || question.length() > 500) {
            throw new BusinessException(400, "问题不能为空且最多 500 字");
        }
        checkRateLimit(memberId);
        response.setHeader("X-Accel-Buffering", "no");
        SseEmitter emitter = new SseEmitter(60_000L);
        streamingExecutor.execute(() -> ragStreamClient.streamChat(memberId, question.trim(), sessionId, emitter));
        return emitter;
    }

    private void checkRateLimit(Long memberId) {
        try {
            String window = String.valueOf(System.currentTimeMillis() / 60_000);
            String rateKey = "milktea:ratelimit:ai:chat:" + memberId + ":" + window;
            Long count = redis.opsForValue().increment(rateKey);
            if (count != null && count == 1L) {
                redis.expire(rateKey, Duration.ofSeconds(70));
            }
            if (count != null && count > RATE_LIMIT_PER_MINUTE) {
                throw new BusinessException(429, "提问太频繁啦，请稍后再试～");
            }
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            log.warn("Redis 限流不可用，跳过限流：{}", e.getMessage());
        }
    }

    private void saveHistory(Long memberId, String question, AiChatResponse resp, long cost) {
        try {
            ChatHistory history = new ChatHistory();
            history.setMemberId(memberId);
            history.setQuestion(question);
            history.setAnswer(resp.answer() == null ? "" : resp.answer());
            history.setHit(resp.hit() ? 1 : 0);
            history.setDegraded(resp.degraded() ? 1 : 0);
            history.setLatencyMs((int) cost);
            chatHistoryMapper.insert(history);
        } catch (Exception e) {
            log.warn("保存聊天记录失败 memberId={}：{}", memberId, e.getMessage());
        }
    }
}
