package com.milktea.planet.client;

/** AI 下游不可用/异常（供 Resilience4j 熔断与重试感知；区别于业务异常 BusinessException）。 */
public class AiServiceUnavailableException extends RuntimeException {

    public AiServiceUnavailableException(String message) {
        super(message);
    }

    public AiServiceUnavailableException(String message, Throwable cause) {
        super(message, cause);
    }
}
