package com.milktea.planet.client;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.milktea.planet.metrics.AiMetrics;
import com.milktea.planet.properties.AiServiceProperties;
import com.milktea.planet.service.ChatHistoryService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.stream.Stream;

/**
 * 调用 Python 的 SSE 流式接口，并把每个 data 事件逐块转发给前端 SseEmitter。
 * 收到 done 事件时把回答写入 chat_history，并把 historyId 注入 done 载荷供前端反馈使用。
 */
@Component
public class RagStreamClient {

    private static final Logger log = LoggerFactory.getLogger(RagStreamClient.class);
    private static final String DONE = "[DONE]";

    private final HttpClient httpClient;

    private final AiServiceProperties properties;
    private final ObjectMapper objectMapper;
    private final ChatHistoryService chatHistoryService;
    private final AiMetrics aiMetrics;

    public RagStreamClient(AiServiceProperties properties,
                           ObjectMapper objectMapper,
                           ChatHistoryService chatHistoryService,
                           AiMetrics aiMetrics) {
        this(properties, objectMapper, chatHistoryService, aiMetrics,
                HttpClient.newBuilder()
                        .connectTimeout(Duration.ofSeconds(2))
                        .version(HttpClient.Version.HTTP_1_1)
                        .build());
    }

    /** 包级可见构造器：便于单元测试注入自定义 HttpClient */
    RagStreamClient(AiServiceProperties properties,
                    ObjectMapper objectMapper,
                    ChatHistoryService chatHistoryService,
                    AiMetrics aiMetrics,
                    HttpClient httpClient) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.chatHistoryService = chatHistoryService;
        this.aiMetrics = aiMetrics;
        this.httpClient = httpClient;
    }

    public void streamChat(Long memberId, String question, String sessionId, SseEmitter emitter) {
        long started = System.currentTimeMillis();
        AtomicBoolean outcomeRecorded = new AtomicBoolean(false);
        try {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("question", question);
            body.put("user_id", memberId);
            if (sessionId != null && !sessionId.isBlank()) {
                body.put("session_id", sessionId);       // P5：多轮会话
            }
            String json = objectMapper.writeValueAsString(body);

            HttpRequest.Builder reqBuilder = HttpRequest.newBuilder(
                            URI.create(properties.getBaseUrl() + "/api/rag/chat/stream"))
                    .timeout(Duration.ofSeconds(60))
                    .header("Content-Type", "application/json")
                    .header("Accept", "text/event-stream")
                    .POST(HttpRequest.BodyPublishers.ofString(json, StandardCharsets.UTF_8));
            // 透传 traceId 便于跨服务排错（第 27/35 课）
            String traceId = org.slf4j.MDC.get("traceId");
            if (traceId != null && !traceId.isBlank()) {
                reqBuilder.header("X-Trace-Id", traceId);
            }
            HttpRequest request = reqBuilder.build();

            HttpResponse<Stream<String>> response = httpClient.send(request, HttpResponse.BodyHandlers.ofLines());
            // 无论状态码是否 200，都必须在 try-with-resources 中关闭响应流，避免连接/资源泄漏
            try (Stream<String> lines = response.body()) {
                if (response.statusCode() != 200) {
                    log.error("Python 流式接口返回异常状态码：{}", response.statusCode());
                    markOutcome(outcomeRecorded, "error");
                    sendError(emitter, "AI 客服暂时不可用");
                    return;
                }
                if (lines == null) {
                    throw new IllegalStateException("RAG 流式响应体为空");
                }
                lines.filter(line -> line.startsWith("data:"))
                        .map(line -> line.substring(5).trim())
                        .takeWhile(payload -> !DONE.equals(payload))
                        .forEach(payload -> {
                            String outgoing = enrichTerminalPayload(payload, memberId, question, started, outcomeRecorded);
                            try {
                                emitter.send(SseEmitter.event().data(outgoing));
                            } catch (IOException e) {
                                throw new UncheckedIOException("客户端已断开", e);
                            }
                        });
            }
            if (!outcomeRecorded.get()) {
                // 流意外结束且未收到 done/error：不能当成成功（可能被截断），按异常通知前端
                log.warn("RAG 流式响应未收到 done/error 事件，按异常处理");
                markOutcome(outcomeRecorded, "error");
                sendError(emitter, "智能客服暂时不可用，请稍后再试");
            } else {
                emitter.complete();
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.warn("RAG 流式转发被中断");
            markOutcome(outcomeRecorded, "error");
            sendError(emitter, "智能客服暂时不可用，请稍后再试");
        } catch (UncheckedIOException e) {
            log.info("前端主动断开流式连接：{}", e.getMessage());
            markOutcome(outcomeRecorded, "rejected");
            emitter.complete();
        } catch (Exception e) {
            log.warn("RAG 流式转发失败：{}", e.getMessage());
            markOutcome(outcomeRecorded, "error");
            sendError(emitter, "智能客服暂时不可用，请稍后再试");
        }
    }

    /** 终态事件（done/error）处理：done 时落库 chat_history 并注入 historyId；error 时记录指标 */
    private String enrichTerminalPayload(String payload, Long memberId, String question,
                                         long started, AtomicBoolean outcomeRecorded) {
        if (!payload.contains("done") && !payload.contains("error")) {
            return payload;
        }
        try {
            JsonNode node = objectMapper.readTree(payload);
            String type = node.path("type").asText("");
            if ("error".equals(type)) {
                markOutcome(outcomeRecorded, "error");
                return payload;
            }
            if (!"done".equals(type)) {
                return payload;
            }
            boolean hit = node.path("hit").asBoolean(true);
            boolean degraded = node.path("degraded").asBoolean(false);
            String answer = node.path("answer").asText("");
            Long historyId = chatHistoryService.record(memberId, question, answer, hit, degraded,
                    System.currentTimeMillis() - started);
            markOutcome(outcomeRecorded, degraded ? "degraded" : "success");
            if (historyId != null && node.isObject()) {
                ObjectNode enriched = (ObjectNode) node;
                enriched.put("historyId", historyId);
                return objectMapper.writeValueAsString(enriched);
            }
            return payload;
        } catch (Exception e) {
            log.warn("处理流式终态事件失败（原样转发）：{}", e.getMessage());
            return payload;
        }
    }

    private void markOutcome(AtomicBoolean recorded, String result) {
        if (recorded.compareAndSet(false, true)) {
            aiMetrics.recordChat("stream", result);
        }
    }

    private void sendError(SseEmitter emitter, String message) {
        try {
            String payload = objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
            emitter.send(SseEmitter.event().data(payload));
            emitter.complete();
        } catch (Exception e) {
            emitter.completeWithError(e);
        }
    }
}
