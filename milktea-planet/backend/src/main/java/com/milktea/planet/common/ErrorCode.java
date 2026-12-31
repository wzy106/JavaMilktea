package com.milktea.planet.common;

public enum ErrorCode {

    SUCCESS(200, "success"),
    BAD_REQUEST(400, "请求参数错误"),
    UNAUTHORIZED(401, "未登录或登录已过期"),
    FORBIDDEN(403, "没有权限执行此操作"),
    NOT_FOUND(404, "资源不存在"),
    CONFLICT(409, "资源状态冲突"),
    TOO_MANY_REQUESTS(429, "请求过于频繁，请稍后再试"),
    SERVICE_UNAVAILABLE(503, "服务暂时不可用，请稍后再试"),
    INSUFFICIENT_STOCK(4001, "库存不足"),
    ORDER_STATUS_INVALID(4002, "订单状态不允许该操作"),
    AI_SERVICE_UNAVAILABLE(5030, "AI 服务暂时不可用，请稍后再试"),
    INTERNAL_ERROR(500, "系统繁忙，请稍后再试");

    private final int code;
    private final String message;

    ErrorCode(int code, String message) {
        this.code = code;
        this.message = message;
    }

    public int getCode() {
        return code;
    }

    public String getMessage() {
        return message;
    }
}
