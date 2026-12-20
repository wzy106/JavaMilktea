package com.milktea.planet.service;

import com.milktea.planet.client.AiServiceClient;
import com.milktea.planet.client.AiServiceUnavailableException;
import com.milktea.planet.dto.AiChatResponse;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.metrics.AiMetrics;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class AiResilienceServiceTest {

    private final AiServiceClient client = mock(AiServiceClient.class);
    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final AiMetrics metrics = new AiMetrics(registry);
    private final AiResilienceService service = new AiResilienceService(client, metrics);

    @Test
    void chatSuccessRecordsSuccessMetric() {
        when(client.chatStrict(1L, "q", null)).thenReturn(
                new AiChatResponse(200, "success", "ok", List.of(), true, false, null));

        AiChatResponse resp = service.chat(1L, "q", null);

        assertEquals("ok", resp.answer());
        assertEquals(1.0, registry.get("milktea_ai_chat_requests_total")
                .tags("mode", "chat", "result", "success").counter().count());
    }

    @Test
    void fallbackDegradesOnUnavailable() {
        AiChatResponse resp = service.chatFallback(1L, "q", null,
                new AiServiceUnavailableException("timeout"));

        assertTrue(resp.degraded());
        assertTrue(resp.answer().contains("繁忙"));
        assertEquals(1.0, registry.get("milktea_ai_chat_requests_total")
                .tags("mode", "chat", "result", "degraded").counter().count());
    }

    @Test
    void fallbackRethrowsBusinessException() {
        BusinessException original = new BusinessException(400, "注入拦截");

        BusinessException thrown = assertThrows(BusinessException.class,
                () -> service.chatFallback(1L, "q", null, original));

        assertSame(original, thrown);
        assertEquals(1.0, registry.get("milktea_ai_chat_requests_total")
                .tags("mode", "chat", "result", "rejected").counter().count());
    }

    @Test
    void fallbackMarksPythonDegradedResponseAsSuccessAtGateway() {
        when(client.chatStrict(1L, "q", "sid")).thenReturn(
                new AiChatResponse(200, "success", "mock answer", List.of(), true, true, null));

        AiChatResponse resp = service.chat(1L, "q", "sid");

        assertTrue(resp.degraded());
        assertFalse(resp.hit() && !resp.degraded());
        assertEquals(1.0, registry.get("milktea_ai_chat_requests_total")
                .tags("mode", "chat", "result", "degraded").counter().count());
    }
}
