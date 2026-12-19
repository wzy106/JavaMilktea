package com.milktea.planet.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

public record CreateOrderRequest(
        @NotNull(message = "饮品 ID 不能为空")
        @Positive(message = "饮品 ID 必须为正数")
        Long drinkId,

        @NotNull(message = "数量不能为空")
        @Min(value = 1, message = "最少点 1 杯")
        @Max(value = 20, message = "单种饮品最多点 20 杯")
        Integer quantity
) {
}
