package com.milktea.planet.client;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.properties.AiServiceProperties;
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
import java.util.stream.Stream;

/**
 * 调用 Python 的 SSE 流式接口，并把每个 data 事件逐块转发给前端 SseEmitter。
 */
@Component
public class RagStreamClient {

    private static final Logger log = LoggerFactory.getLogger(RagStreamClient.class);
    private static final String DONE = "[DONE]";

    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(2))
            .version(HttpClient.Version.HTTP_1_1)
            .build();

    private final AiServiceProperties properties;
    private final ObjectMapper objectMapper;

    public RagStreamClient(AiServiceProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public void streamChat(Long memberId, String question, String sessionId, SseEmitter emitter) {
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
            if (response.statusCode() != 200) {
                log.error("Python 流式接口返回异常状态码：{}", response.statusCode());
                sendError(emitter, "AI 客服暂时不可用");
                return;
            }

            try (Stream<String> lines = response.body()) {
                lines.filter(line -> line.startsWith("data:"))
                        .map(line -> line.substring(5).trim())
                        .takeWhile(payload -> !DONE.equals(payload))
                        .forEach(payload -> {
                            try {
                                emitter.send(SseEmitter.event().data(payload));
                            } catch (IOException e) {
                                throw new UncheckedIOException("客户端已断开", e);
                            }
                        });
            }
            emitter.complete();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.warn("RAG 流式转发被中断");
            sendError(emitter, "智能客服暂时不可用，请稍后再试");
        } catch (UncheckedIOException e) {
            log.info("前端主动断开流式连接：{}", e.getMessage());
            emitter.complete();
        } catch (Exception e) {
            log.warn("RAG 流式转发失败：{}", e.getMessage());
            sendError(emitter, "智能客服暂时不可用，请稍后再试");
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
