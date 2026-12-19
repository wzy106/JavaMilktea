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
        boolean degraded
) {

    public AiChatResponse {
        if (sources == null) {
            sources = List.of();
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Source(String title, String snippet) {
    }

    public static AiChatResponse fallback(String answer) {
        return new AiChatResponse(200, "fallback", answer, List.of(), false, true);
    }
}
