package com.milktea.planet.service.impl;

import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.dto.OrderDetailVO;
import com.milktea.planet.entity.Drink;
import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OrderItem;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.DrinkMapper;
import com.milktea.planet.mapper.OrderMapper;
import com.milktea.planet.mq.OrderPaidPublisher;
import com.milktea.planet.service.OrderService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Service
public class OrderServiceImpl implements OrderService {

    private static final Logger log = LoggerFactory.getLogger(OrderServiceImpl.class);

    private final OrderMapper orderMapper;
    private final DrinkMapper drinkMapper;
    private final OrderPaidPublisher orderPaidPublisher;

    public OrderServiceImpl(OrderMapper orderMapper, DrinkMapper drinkMapper, OrderPaidPublisher orderPaidPublisher) {
        this.orderMapper = orderMapper;
        this.drinkMapper = drinkMapper;
        this.orderPaidPublisher = orderPaidPublisher;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Order createOrder(Long memberId, CreateOrderRequest request) {
        Long drinkId = request.drinkId();
        Integer quantity = request.quantity();

        // 1. 原子条件扣库存，防并发超卖
        int affected = drinkMapper.deductStock(drinkId, quantity);
        if (affected == 0) {
            throw new BusinessException(ErrorCode.INSUFFICIENT_STOCK, "库存不足或饮品已下架，下单失败");
        }

        // 2. 查询饮品信息（价格/名称快照）
        Drink drink = drinkMapper.selectById(drinkId);
        if (drink == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "饮品不存在");
        }

        // 3. 创建订单
        Order order = new Order();
        order.setOrderNo("MT" + UUID.randomUUID().toString().replace("-", "").substring(0, 16).toUpperCase());
        order.setMemberId(memberId);
        order.setStatus("UNPAID");
        order.setTotalCents(drink.getPriceCents() * quantity);
        orderMapper.insertOrder(order);          // 自增主键回填 order.id

        // 4. 创建订单明细（保存快照）
        OrderItem item = new OrderItem();
        item.setOrderId(order.getId());
        item.setDrinkId(drinkId);
        item.setDrinkName(drink.getName());
        item.setUnitPriceCents(drink.getPriceCents());
        item.setQuantity(quantity);
        orderMapper.insertOrderItem(item);

        return order;
    }

    @Override
    public OrderDetailVO getOrder(Long memberId, Long orderId) {
        Order order = orderMapper.selectOrderById(orderId);
        if (order == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "订单不存在");
        }
        if (!order.getMemberId().equals(memberId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权查看他人订单");
        }
        return new OrderDetailVO(order.getId(), order.getOrderNo(), order.getMemberId(),
                order.getStatus(), order.getTotalCents(), orderMapper.selectItemsByOrderId(orderId));
    }

    @Override
    public List<Order> listMyOrders(Long memberId) {
        return orderMapper.selectOrdersByMemberId(memberId);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void payOrder(Long memberId, Long orderId) {
        Order order = orderMapper.selectOrderById(orderId);
        if (order == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "订单不存在");
        }
        if (!order.getMemberId().equals(memberId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权操作他人订单");
        }
        if (!"UNPAID".equals(order.getStatus())) {
            throw new BusinessException(ErrorCode.ORDER_STATUS_INVALID, "订单状态不允许支付");
        }
        int affected = orderMapper.updateStatusPaid(orderId);
        if (affected == 0) {
            throw new BusinessException(ErrorCode.CONFLICT, "订单状态已变化，请刷新后重试");
        }
        order.setStatus("PAID");
        orderPaidPublisher.publishAfterCommit(order);   // 事务提交后发 MQ：发券、加积分、打小票
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void cancelOrder(Long memberId, Long orderId) {
        Order order = orderMapper.selectOrderById(orderId);
        if (order == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "订单不存在");
        }
        if (!order.getMemberId().equals(memberId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权操作他人订单");
        }
        if (!"UNPAID".equals(order.getStatus())) {
            throw new BusinessException(ErrorCode.ORDER_STATUS_INVALID, "当前状态不可取消");
        }
        int affected = orderMapper.cancelOrder(orderId, memberId);
        if (affected == 0) {
            throw new BusinessException(ErrorCode.CONFLICT, "订单状态已变化，请刷新后重试");
        }
        restoreStock(orderId);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public int cancelTimeoutOrders(int timeoutMinutes) {
        LocalDateTime deadline = LocalDateTime.now().minusMinutes(timeoutMinutes);
        List<Order> expired = orderMapper.selectUnpaidBefore(deadline, 100);
        int cancelled = 0;
        for (Order order : expired) {
            try {
                if (orderMapper.cancelTimeoutOrder(order.getId()) == 0) {
                    continue;   // 已被支付/取消
                }
                restoreStock(order.getId());
                cancelled++;
            } catch (Exception e) {
                log.error("取消超时订单失败，orderId={}", order.getId(), e);
            }
        }
        if (cancelled > 0) {
            log.info("定时取消超时订单 {} 笔", cancelled);
        }
        return cancelled;
    }

    private void restoreStock(Long orderId) {
        List<OrderItem> items = orderMapper.selectItemsByOrderId(orderId);
        for (OrderItem item : items) {
            drinkMapper.updateStockAdd(item.getDrinkId(), item.getQuantity());
        }
    }
}
