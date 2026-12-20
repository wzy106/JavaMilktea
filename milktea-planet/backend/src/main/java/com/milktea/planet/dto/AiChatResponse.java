package com.milktea.planet.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiChatResponse(
        int code,
        String message,
        String answer,
        List<Source> sources,
        boolean hit,
        boolean degraded,
        Long historyId
) {

    public AiChatResponse {
        if (sources == null) {
            sources = List.of();
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Source(String title, String snippet) {
    }

    /** 附上 chat_history 主键，供前端提交 👍/👎 反馈时关联（第 30 课） */
    public AiChatResponse withHistoryId(Long id) {
        return new AiChatResponse(code, message, answer, sources, hit, degraded, id);
    }

    public static AiChatResponse fallback(String answer) {
        return new AiChatResponse(200, "fallback", answer, List.of(), false, true, null);
    }
}
