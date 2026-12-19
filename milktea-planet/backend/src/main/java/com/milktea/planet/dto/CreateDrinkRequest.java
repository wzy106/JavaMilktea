package com.milktea.planet.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;

public record CreateDrinkRequest(
        @NotBlank(message = "饮品名称不能为空")
        String name,

        @NotBlank(message = "饮品分类不能为空")
        @Pattern(regexp = "MILK_TEA|FRUIT_TEA|COFFEE", message = "分类只能是 MILK_TEA / FRUIT_TEA / COFFEE")
        String category,

        @NotNull(message = "价格不能为空")
        @Positive(message = "价格必须大于 0 分")
        Long priceCents,

        @NotNull(message = "库存不能为空")
        @Min(value = 0, message = "库存不能为负数")
        Integer stock
) {
}
