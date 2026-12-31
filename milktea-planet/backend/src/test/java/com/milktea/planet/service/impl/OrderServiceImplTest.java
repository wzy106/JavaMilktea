package com.milktea.planet.service.impl;

import com.milktea.planet.dto.CreateOrderRequest;
import com.milktea.planet.entity.Drink;
import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OrderItem;
import com.milktea.planet.mapper.DrinkMapper;
import com.milktea.planet.mapper.OrderMapper;
import com.milktea.planet.mq.OrderPaidPublisher;
import com.milktea.planet.service.DrinkCacheEvictor;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;

import java.time.LocalDateTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class OrderServiceImplTest {

    private OrderMapper orderMapper;
    private DrinkMapper drinkMapper;
    private OrderPaidPublisher publisher;
    private PlatformTransactionManager transactionManager;
    private DrinkCacheEvictor cacheEvictor;
    private OrderServiceImpl service;

    @BeforeEach
    void setUp() {
        orderMapper = mock(OrderMapper.class);
        drinkMapper = mock(DrinkMapper.class);
        publisher = mock(OrderPaidPublisher.class);
        transactionManager = mock(PlatformTransactionManager.class);
        cacheEvictor = mock(DrinkCacheEvictor.class);
        service = new OrderServiceImpl(orderMapper, drinkMapper, publisher, transactionManager, cacheEvictor);
    }

    private Order order(long id) {
        Order o = new Order();
        o.setId(id);
        o.setOrderNo("MT" + id);
        o.setMemberId(1L);
        o.setStatus("UNPAID");
        o.setTotalCents(1550L);
        return o;
    }

    private OrderItem item(long drinkId, int quantity) {
        OrderItem item = new OrderItem();
        item.setDrinkId(drinkId);
        item.setQuantity(quantity);
        return item;
    }

    @Test
    void cancelTimeoutOrdersRollsBackFailedOrderAndContinuesNextInOwnTransaction() {
        when(orderMapper.selectUnpaidBefore(any(LocalDateTime.class), eq(100)))
                .thenReturn(List.of(order(1L), order(2L)));
        when(orderMapper.cancelTimeoutOrder(1L)).thenReturn(1);
        when(orderMapper.cancelTimeoutOrder(2L)).thenReturn(1);
        TransactionStatus status1 = mock(TransactionStatus.class);
        TransactionStatus status2 = mock(TransactionStatus.class);
        when(transactionManager.getTransaction(any(TransactionDefinition.class))).thenReturn(status1, status2);
        // 第 1 笔回补库存失败 → 该笔回滚，不应提交「已取消」状态
        when(orderMapper.selectItemsByOrderId(1L)).thenThrow(new RuntimeException("db error"));
        when(orderMapper.selectItemsByOrderId(2L)).thenReturn(List.of(item(5L, 2)));

        int cancelled = service.cancelTimeoutOrders(30);

        assertEquals(1, cancelled);
        verify(transactionManager).rollback(status1);
        verify(transactionManager, never()).commit(status1);
        verify(transactionManager).commit(status2);
        verify(transactionManager, never()).rollback(status2);
        verify(drinkMapper).updateStockAdd(5L, 2);
        verify(cacheEvictor).evictAll(List.of(5L));

        ArgumentCaptor<TransactionDefinition> def = ArgumentCaptor.forClass(TransactionDefinition.class);
        verify(transactionManager, times(2)).getTransaction(def.capture());
        assertEquals(TransactionDefinition.PROPAGATION_REQUIRES_NEW,
                def.getValue().getPropagationBehavior());
    }

    @Test
    void cancelTimeoutOrdersSkipsAlreadyPaidAndCountsOnlyCancelled() {
        when(orderMapper.selectUnpaidBefore(any(LocalDateTime.class), eq(100)))
                .thenReturn(List.of(order(1L), order(2L)));
        when(orderMapper.cancelTimeoutOrder(1L)).thenReturn(0); // 已被支付/取消
        when(orderMapper.cancelTimeoutOrder(2L)).thenReturn(1);
        when(transactionManager.getTransaction(any(TransactionDefinition.class)))
                .thenReturn(mock(TransactionStatus.class), mock(TransactionStatus.class));
        when(orderMapper.selectItemsByOrderId(2L)).thenReturn(List.of(item(3L, 1)));

        int cancelled = service.cancelTimeoutOrders(30);

        assertEquals(1, cancelled);
        verify(orderMapper, never()).selectItemsByOrderId(1L);
        verify(drinkMapper).updateStockAdd(3L, 1);
        verify(cacheEvictor).evictAll(List.of(3L));
    }

    @Test
    void createOrderDeductsStockAndEvictsDrinkCache() {
        when(drinkMapper.deductStock(9L, 2)).thenReturn(1);
        Drink drink = new Drink();
        drink.setId(9L);
        drink.setName("生椰拿铁");
        drink.setPriceCents(1800L);
        when(drinkMapper.selectById(9L)).thenReturn(drink);
        doAnswer(inv -> {
            Order o = inv.getArgument(0);
            o.setId(100L);
            return 1;
        }).when(orderMapper).insertOrder(any(Order.class));

        Order created = service.createOrder(1L, new CreateOrderRequest(9L, 2));

        assertEquals(3600L, created.getTotalCents());
        verify(cacheEvictor).evict(9L);
        verify(orderMapper).insertOrderItem(any(OrderItem.class));
    }

    @Test
    void cancelOrderRestoresStockAndEvictsDrinkCache() {
        Order order = order(11L);
        when(orderMapper.selectOrderById(11L)).thenReturn(order);
        when(orderMapper.cancelOrder(11L, 1L)).thenReturn(1);
        when(orderMapper.selectItemsByOrderId(11L)).thenReturn(List.of(item(9L, 3)));

        service.cancelOrder(1L, 11L);

        verify(drinkMapper).updateStockAdd(9L, 3);
        verify(cacheEvictor).evictAll(List.of(9L));
    }
}
