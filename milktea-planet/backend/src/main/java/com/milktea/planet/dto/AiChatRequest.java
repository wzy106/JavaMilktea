package com.milktea.planet.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record AiChatRequest(
        @NotBlank(message = "问题不能为空")
        @Size(max = 500, message = "问题最多 500 字")
        String question,

        @Size(max = 64, message = "会话 ID 最多 64 个字符")
        String sessionId
) {
}
