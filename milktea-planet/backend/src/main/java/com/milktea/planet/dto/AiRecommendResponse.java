package com.milktea.planet.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiRecommendResponse(
        int code,
        String message,
        boolean degraded,
        List<Recommendation> recommendations
) {

    public AiRecommendResponse {
        if (recommendations == null) {
            recommendations = List.of();
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record Recommendation(
            String name,
            String reason,
            @JsonProperty("price_cents") Long priceCents
    ) {
    }

    public static AiRecommendResponse fallback() {
        return new AiRecommendResponse(
                200,
                "AI 服务繁忙，已为你展示热销推荐",
                true,
                List.of(new Recommendation("波霸奶茶", "门店热销 TOP1，经典不出错", 1550L))
        );
    }
}
