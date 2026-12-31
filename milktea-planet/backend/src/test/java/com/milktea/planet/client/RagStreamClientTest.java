package com.milktea.planet.client;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.metrics.AiMetrics;
import com.milktea.planet.properties.AiServiceProperties;
import com.milktea.planet.service.ChatHistoryService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSession;
import java.io.IOException;
import java.net.Authenticator;
import java.net.CookieHandler;
import java.net.ProxySelector;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpHeaders;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class RagStreamClientTest {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final ChatHistoryService chatHistoryService = mock(ChatHistoryService.class);
    private final AiMetrics aiMetrics = mock(AiMetrics.class);
    private AiServiceProperties properties;

    @BeforeEach
    void setUp() {
        properties = new AiServiceProperties();
        properties.setBaseUrl("http://ai.test");
    }

    private RagStreamClient client(HttpClient httpClient) {
        return new RagStreamClient(properties, objectMapper, chatHistoryService, aiMetrics, httpClient);
    }

    @Test
    void non200ResponseClosesBodyStreamAndSendsError() {
        AtomicBoolean closed = new AtomicBoolean();
        Stream<String> body = Stream.of("data: {\"type\":\"done\"}").onClose(() -> closed.set(true));
        RecordingSseEmitter emitter = new RecordingSseEmitter();

        client(new FakeHttpClient(500, body)).streamChat(1L, "你好", null, emitter);

        assertTrue(closed.get(), "非 200 响应的 body 流必须被关闭");
        verify(aiMetrics).recordChat("stream", "error");
        verify(aiMetrics, never()).recordChat("stream", "success");
        verify(chatHistoryService, never())
                .record(anyLong(), anyString(), anyString(), anyBoolean(), anyBoolean(), anyLong());
        assertTrue(emitter.completed.get());
        assertTrue(emitter.events.stream().anyMatch(e -> e.contains("\"type\":\"error\"")));
    }

    @Test
    void streamEndingWithoutDoneIsTreatedAsErrorNotSuccess() {
        AtomicBoolean closed = new AtomicBoolean();
        Stream<String> body = Stream.of("data: {\"type\":\"delta\",\"content\":\"半截回答\"}")
                .onClose(() -> closed.set(true));
        RecordingSseEmitter emitter = new RecordingSseEmitter();

        client(new FakeHttpClient(200, body)).streamChat(7L, "你好", null, emitter);

        assertTrue(closed.get());
        verify(aiMetrics).recordChat("stream", "error");
        verify(aiMetrics, never()).recordChat("stream", "success");
        verify(chatHistoryService, never())
                .record(anyLong(), anyString(), anyString(), anyBoolean(), anyBoolean(), anyLong());
        assertTrue(emitter.events.stream().anyMatch(e -> e.contains("半截回答")));
        assertTrue(emitter.events.stream().anyMatch(e -> e.contains("\"type\":\"error\"")));
        assertTrue(emitter.completed.get());
        assertTrue(emitter.errors.isEmpty());
    }

    @Test
    void doneEventRecordsHistoryInjectsHistoryIdAndMarksSuccess() {
        when(chatHistoryService.record(eq(7L), eq("你好"), eq("你好呀"), eq(true), eq(false), anyLong()))
                .thenReturn(99L);
        AtomicBoolean closed = new AtomicBoolean();
        Stream<String> body = Stream.of(
                        "data: {\"type\":\"delta\",\"content\":\"你好呀\"}",
                        "data: {\"type\":\"done\",\"answer\":\"你好呀\",\"hit\":true,\"degraded\":false}")
                .onClose(() -> closed.set(true));
        RecordingSseEmitter emitter = new RecordingSseEmitter();

        client(new FakeHttpClient(200, body)).streamChat(7L, "你好", null, emitter);

        assertTrue(closed.get());
        verify(aiMetrics).recordChat("stream", "success");
        verify(chatHistoryService).record(eq(7L), eq("你好"), eq("你好呀"), eq(true), eq(false), anyLong());
        assertTrue(emitter.events.stream().anyMatch(e -> e.contains("\"historyId\":99")));
        assertTrue(emitter.completed.get());
    }

    private static final class RecordingSseEmitter extends SseEmitter {
        final List<String> events = new ArrayList<>();
        final AtomicBoolean completed = new AtomicBoolean();
        final List<Throwable> errors = new ArrayList<>();

        RecordingSseEmitter() {
            super(60_000L);
        }

        @Override
        public void send(SseEventBuilder builder) throws IOException {
            for (var part : builder.build()) {
                events.add(String.valueOf(part.getData()));
            }
        }

        @Override
        public void send(Object object) {
            events.add(String.valueOf(object));
        }

        @Override
        public void complete() {
            completed.set(true);
        }

        @Override
        public void completeWithError(Throwable failure) {
            errors.add(failure);
            completed.set(true);
        }
    }

    private static final class FakeHttpClient extends HttpClient {
        private final int status;
        private final Stream<String> body;

        FakeHttpClient(int status, Stream<String> body) {
            this.status = status;
            this.body = body;
        }

        @Override
        @SuppressWarnings("unchecked")
        public <T> HttpResponse<T> send(HttpRequest request, HttpResponse.BodyHandler<T> responseBodyHandler) {
            return (HttpResponse<T>) new FakeResponse(status, body);
        }

        @Override
        public <T> CompletableFuture<HttpResponse<T>> sendAsync(HttpRequest request,
                                                               HttpResponse.BodyHandler<T> responseBodyHandler) {
            throw new UnsupportedOperationException();
        }

        @Override
        public <T> CompletableFuture<HttpResponse<T>> sendAsync(HttpRequest request,
                                                               HttpResponse.BodyHandler<T> responseBodyHandler,
                                                               HttpResponse.PushPromiseHandler<T> pushPromiseHandler) {
            throw new UnsupportedOperationException();
        }

        @Override
        public Optional<CookieHandler> cookieHandler() {
            return Optional.empty();
        }

        @Override
        public Optional<Duration> connectTimeout() {
            return Optional.of(Duration.ofSeconds(2));
        }

        @Override
        public Redirect followRedirects() {
            return Redirect.NEVER;
        }

        @Override
        public Optional<ProxySelector> proxy() {
            return Optional.empty();
        }

        @Override
        public SSLContext sslContext() {
            return null;
        }

        @Override
        public SSLParameters sslParameters() {
            return null;
        }

        @Override
        public Optional<Authenticator> authenticator() {
            return Optional.empty();
        }

        @Override
        public Version version() {
            return Version.HTTP_1_1;
        }

        @Override
        public Optional<Executor> executor() {
            return Optional.empty();
        }
    }

    private static final class FakeResponse implements HttpResponse<Stream<String>> {
        private final int status;
        private final Stream<String> body;

        FakeResponse(int status, Stream<String> body) {
            this.status = status;
            this.body = body;
        }

        @Override
        public int statusCode() {
            return status;
        }

        @Override
        public HttpRequest request() {
            return null;
        }

        @Override
        public Optional<HttpResponse<Stream<String>>> previousResponse() {
            return Optional.empty();
        }

        @Override
        public HttpHeaders headers() {
            return HttpHeaders.of(Map.of(), (k, v) -> true);
        }

        @Override
        public Stream<String> body() {
            return body;
        }

        @Override
        public Optional<SSLSession> sslSession() {
            return Optional.empty();
        }

        @Override
        public URI uri() {
            return URI.create("http://ai.test/api/rag/chat/stream");
        }

        @Override
        public HttpClient.Version version() {
            return HttpClient.Version.HTTP_1_1;
        }
    }
}
