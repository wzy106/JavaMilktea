package com.milktea.planet.service;

import com.milktea.planet.client.AiServiceClient;
import com.milktea.planet.dto.AiChatResponse;
import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * AI 网关弹性层（P6）：重试 → 熔断 → 降级兜底。
 * 注意：流式 SSE 接口不做自动重试（已输出 token 无法重放）；此服务只用于非流式 /api/ai/chat。
 */
@Service
public class AiResilienceService {

    private static final Logger log = LoggerFactory.getLogger(AiResilienceService.class);

    private final AiServiceClient aiServiceClient;

    public AiResilienceService(AiServiceClient aiServiceClient) {
        this.aiServiceClient = aiServiceClient;
    }

    @CircuitBreaker(name = "aiService", fallbackMethod = "chatFallback")
    @Retry(name = "aiService")
    public AiChatResponse chat(Long memberId, String question, String sessionId) {
        return aiServiceClient.chatStrict(memberId, question, sessionId);
    }

    /** fallback 签名：原参数 + Throwable；返回友好降级回答（不抛异常） */
    public AiChatResponse chatFallback(Long memberId, String question, String sessionId, Throwable ex) {
        // 4xx（护栏拦截 / 参数校验）是用户输入问题，不算服务故障：原样抛给全局异常处理器返回 400
        if (ex instanceof com.milktea.planet.exception.BusinessException be) {
            throw be;
        }
        log.warn("AI 客服熔断/重试失败降级：memberId={}, error={}", memberId, ex.getClass().getSimpleName());
        return AiChatResponse.fallback("智能客服暂时繁忙，您可以稍后再试，或联系人工客服：400-000-1234。");
    }
}
