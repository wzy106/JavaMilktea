package com.milktea.planet.config;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class TraceIdFilterTest {

    private final TraceIdFilter filter = new TraceIdFilter();

    @AfterEach
    void tearDown() {
        MDC.clear();
    }

    @Test
    void generatesTraceIdWhenMissingAndClearsMdcAfterRequest() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/drinks");
        MockHttpServletResponse response = new MockHttpServletResponse();
        AtomicReference<String> inside = new AtomicReference<>();

        filter.doFilter(request, response, (req, res) -> inside.set(MDC.get("traceId")));

        assertNotNull(inside.get());
        assertEquals(32, inside.get().length());
        assertEquals(inside.get(), response.getHeader("X-Trace-Id"));
        assertNull(MDC.get("traceId"), "请求结束后必须清理 MDC");
    }

    @Test
    void preservesValidIncomingTraceId() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/orders/my");
        request.addHeader("X-Trace-Id", "trace-eval-123456");
        MockHttpServletResponse response = new MockHttpServletResponse();
        AtomicReference<String> inside = new AtomicReference<>();

        filter.doFilter(request, response, (req, res) -> inside.set(MDC.get("traceId")));

        assertEquals("trace-eval-123456", inside.get());
        assertEquals("trace-eval-123456", response.getHeader("X-Trace-Id"));
    }

    @Test
    void replacesInvalidTraceId() throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/drinks");
        request.addHeader("X-Trace-Id", "<script>alert(1)</script>");
        MockHttpServletResponse response = new MockHttpServletResponse();
        AtomicReference<String> inside = new AtomicReference<>();

        filter.doFilter(request, response, (req, res) -> inside.set(MDC.get("traceId")));

        assertNotNull(inside.get());
        assertNotEquals("<script>alert(1)</script>", inside.get());
        assertTrue(inside.get().matches("[0-9a-f]{32}"));
        assertEquals(inside.get(), response.getHeader("X-Trace-Id"));
    }
}
