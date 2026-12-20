package com.milktea.planet.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public record AiFeedbackRequest(
        @NotNull(message = "chatHistoryId 不能为空")
        @Positive(message = "chatHistoryId 必须为正数")
        Long chatHistoryId,

        @NotNull(message = "rating 不能为空")
        Integer rating,

        @Size(max = 500, message = "评价最多 500 字")
        String comment
) {
}
