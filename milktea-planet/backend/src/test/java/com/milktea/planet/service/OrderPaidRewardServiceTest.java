package com.milktea.planet.service;

import com.milktea.planet.mapper.CouponMapper;
import com.milktea.planet.mapper.MemberMapper;
import com.milktea.planet.mapper.PointsLogMapper;
import com.milktea.planet.mq.OrderPaidMessage;
import org.junit.jupiter.api.Test;
import org.springframework.transaction.annotation.Transactional;

import java.lang.reflect.Method;
import java.time.LocalDateTime;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class OrderPaidRewardServiceTest {

    private final PointsLogMapper pointsLogMapper = mock(PointsLogMapper.class);
    private final MemberMapper memberMapper = mock(MemberMapper.class);
    private final CouponMapper couponMapper = mock(CouponMapper.class);
    private final OrderPaidRewardService service =
            new OrderPaidRewardService(pointsLogMapper, memberMapper, couponMapper);

    private OrderPaidMessage message(String messageId, long totalCents) {
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId(messageId);
        msg.setOrderId(10L);
        msg.setOrderNo("MT0001");
        msg.setMemberId(1L);
        msg.setTotalCents(totalCents);
        return msg;
    }

    @Test
    void grantPointsInsertsLogAndAddsPointsInSameTransactionalMethod() {
        when(pointsLogMapper.insertIgnore(1L, 10L, "m1", 31, "订单支付奖励")).thenReturn(1);

        assertTrue(service.grantPoints(message("m1", 3100L)));

        verify(pointsLogMapper).insertIgnore(1L, 10L, "m1", 31, "订单支付奖励");
        verify(memberMapper).addPoints(1L, 31);
    }

    @Test
    void grantPointsDuplicateMessageDoesNotAddPoints() {
        when(pointsLogMapper.insertIgnore(1L, 10L, "m1", 31, "订单支付奖励")).thenReturn(0);

        assertFalse(service.grantPoints(message("m1", 3100L)));

        verify(pointsLogMapper).insertIgnore(1L, 10L, "m1", 31, "订单支付奖励");
        verify(memberMapper, never()).addPoints(anyLong(), anyInt());
    }

    @Test
    void grantPointsPropagatesAddPointsFailureForRollback() {
        when(pointsLogMapper.insertIgnore(anyLong(), anyLong(), anyString(), anyInt(), anyString())).thenReturn(1);
        when(memberMapper.addPoints(1L, 31)).thenThrow(new RuntimeException("db down"));

        assertThrows(RuntimeException.class, () -> service.grantPoints(message("m1", 3100L)));
    }

    @Test
    void grantPointsSkipsWhenAmountLessThanOneYuan() {
        assertFalse(service.grantPoints(message("m1", 50L)));

        verifyNoInteractions(pointsLogMapper, memberMapper);
    }

    @Test
    void grantPointsAndIssueCouponAreTransactional() throws Exception {
        Method grant = OrderPaidRewardService.class.getMethod("grantPoints", OrderPaidMessage.class);
        Method issue = OrderPaidRewardService.class.getMethod("issueCoupon", OrderPaidMessage.class);
        assertNotNull(grant.getAnnotation(Transactional.class));
        assertNotNull(issue.getAnnotation(Transactional.class));
    }

    @Test
    void issueCouponInsertsCouponWithAmountByOrderTotal() {
        when(couponMapper.insertIgnore(eq(1L), eq(10L), eq("PAID_GIFT"), eq(500L), any(LocalDateTime.class)))
                .thenReturn(1);

        assertTrue(service.issueCoupon(message("m1", 3100L)));

        verify(couponMapper).insertIgnore(eq(1L), eq(10L), eq("PAID_GIFT"), eq(500L), any(LocalDateTime.class));
    }

    @Test
    void issueCouponUsesLowAmountBelowThreshold() {
        when(couponMapper.insertIgnore(eq(1L), eq(10L), eq("PAID_GIFT"), eq(300L), any(LocalDateTime.class)))
                .thenReturn(1);

        assertTrue(service.issueCoupon(message("m2", 1200L)));

        verify(couponMapper).insertIgnore(eq(1L), eq(10L), eq("PAID_GIFT"), eq(300L), any(LocalDateTime.class));
    }

    @Test
    void issueCouponDuplicateMessageIsTreatedAsProcessed() {
        when(couponMapper.insertIgnore(eq(1L), eq(10L), eq("PAID_GIFT"), eq(500L), any(LocalDateTime.class)))
                .thenReturn(0);

        assertFalse(service.issueCoupon(message("m1", 3100L)));
    }
}
