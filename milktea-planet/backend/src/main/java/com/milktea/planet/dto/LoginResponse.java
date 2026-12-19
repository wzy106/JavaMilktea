package com.milktea.planet.dto;

public record LoginResponse(
        String token,
        Long memberId,
        String name,
        String role
) {
}
