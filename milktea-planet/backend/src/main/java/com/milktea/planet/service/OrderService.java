package com.milktea.planet.service;

import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.dto.OrderDetailVO;
import com.milktea.planet.entity.Order;

import java.util.List;

public interface OrderService {

    Order createOrder(Long memberId, CreateOrderRequest request);

    OrderDetailVO getOrder(Long memberId, Long orderId);

    List<Order> listMyOrders(Long memberId);

    void payOrder(Long memberId, Long orderId);

    void cancelOrder(Long memberId, Long orderId);

    int cancelTimeoutOrders(int timeoutMinutes);
}
