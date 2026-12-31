package com.milktea.planet.mq;

import com.milktea.planet.service.OrderPaidRewardService;
import com.rabbitmq.client.Channel;
import org.junit.jupiter.api.Test;

import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class CouponConsumerTest {

    private final OrderPaidRewardService rewardService = mock(OrderPaidRewardService.class);
    private final Channel channel = mock(Channel.class);
    private final CouponConsumer consumer = new CouponConsumer(rewardService);

    private OrderPaidMessage message() {
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId("msg-1");
        msg.setOrderId(10L);
        msg.setOrderNo("MT1");
        msg.setMemberId(1L);
        msg.setTotalCents(3100L);
        return msg;
    }

    @Test
    void successAcksMessage() throws Exception {
        OrderPaidMessage msg = message();
        when(rewardService.issueCoupon(msg)).thenReturn(true);

        consumer.onOrderPaid(msg, channel, 11L);

        verify(rewardService).issueCoupon(msg);
        verify(channel).basicAck(11L, false);
        verify(channel, never()).basicNack(anyLong(), anyBoolean(), anyBoolean());
    }

    @Test
    void duplicateMessageStillAcks() throws Exception {
        OrderPaidMessage msg = message();
        when(rewardService.issueCoupon(msg)).thenReturn(false);

        consumer.onOrderPaid(msg, channel, 12L);

        verify(channel).basicAck(12L, false);
        verify(channel, never()).basicNack(anyLong(), anyBoolean(), anyBoolean());
    }

    @Test
    void dbFailureNacksWithRequeueTrue() throws Exception {
        OrderPaidMessage msg = message();
        when(rewardService.issueCoupon(msg)).thenThrow(new RuntimeException("db down"));

        consumer.onOrderPaid(msg, channel, 13L);

        verify(channel).basicNack(13L, false, true);
        verify(channel, never()).basicAck(anyLong(), anyBoolean());
    }
}
