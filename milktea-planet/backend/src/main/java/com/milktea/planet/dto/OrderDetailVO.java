package com.milktea.planet.dto;

import com.milktea.planet.entity.OrderItem;

import java.util.List;

public record OrderDetailVO(
        Long id,
        String orderNo,
        Long memberId,
        String status,
        Long totalCents,
        List<OrderItem> items
) {
}
