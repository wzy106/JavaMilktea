package com.milktea.planet.controller;

import com.milktea.planet.common.Result;
import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.dto.OrderDetailVO;
import com.milktea.planet.entity.Order;
import com.milktea.planet.service.OrderService;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;

    public OrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    @PostMapping
    public Result<Order> create(@Valid @RequestBody CreateOrderRequest request,
                                @AuthenticationPrincipal Long memberId) {
        return Result.success(orderService.createOrder(memberId, request));
    }

    @GetMapping("/my")
    public Result<List<Order>> myOrders(@AuthenticationPrincipal Long memberId) {
        return Result.success(orderService.listMyOrders(memberId));
    }

    @GetMapping("/{id}")
    public Result<OrderDetailVO> detail(@PathVariable Long id,
                                        @AuthenticationPrincipal Long memberId) {
        return Result.success(orderService.getOrder(memberId, id));
    }

    @PostMapping("/{id}/pay")
    public Result<Void> pay(@PathVariable Long id, @AuthenticationPrincipal Long memberId) {
        orderService.payOrder(memberId, id);
        return Result.success();
    }

    @PostMapping("/{id}/cancel")
    public Result<Void> cancel(@PathVariable Long id, @AuthenticationPrincipal Long memberId) {
        orderService.cancelOrder(memberId, id);
        return Result.success();
    }
}
