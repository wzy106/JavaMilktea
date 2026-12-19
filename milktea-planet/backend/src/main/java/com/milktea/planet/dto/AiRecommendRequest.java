package com.milktea.planet.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

public record AiRecommendRequest(
        @Size(max = 20, message = "心情描述最多 20 字")
        String mood,

        @NotBlank(message = "请选择偏好的品类")
        @Pattern(regexp = "奶茶|果茶|咖啡", message = "偏好只能是：奶茶/果茶/咖啡")
        String preference,

        @Min(value = 100, message = "预算最低 1 元")
        @Max(value = 100000, message = "预算上限 1000 元")
        Integer maxPriceCents
) {
}
