package com.milktea.planet.metrics;

import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

/**
 * Java 网关层自定义 Micrometer 指标（第 35 课），由 /actuator/prometheus 暴露。
 * 低基数标签：mode=chat|stream，result=success|degraded|rejected|error，rating=up|down。
 */
@Component
public class AiMetrics {

    private final MeterRegistry registry;

    public AiMetrics(MeterRegistry registry) {
        this.registry = registry;
    }

    public void recordChat(String mode, String result) {
        registry.counter("milktea_ai_chat_requests_total", "mode", mode, "result", result).increment();
    }

    public void recordFeedback(int rating) {
        registry.counter("milktea_ai_feedback_total", "rating", rating == 1 ? "up" : "down").increment();
    }
}
