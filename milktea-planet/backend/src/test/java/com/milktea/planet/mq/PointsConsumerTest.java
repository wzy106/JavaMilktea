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

class PointsConsumerTest {

    private final OrderPaidRewardService rewardService = mock(OrderPaidRewardService.class);
    private final Channel channel = mock(Channel.class);
    private final PointsConsumer consumer = new PointsConsumer(rewardService);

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
        when(rewardService.grantPoints(msg)).thenReturn(true);

        consumer.onOrderPaid(msg, channel, 7L);

        verify(rewardService).grantPoints(msg);
        verify(channel).basicAck(7L, false);
        verify(channel, never()).basicNack(anyLong(), anyBoolean(), anyBoolean());
    }

    @Test
    void duplicateMessageStillAcks() throws Exception {
        OrderPaidMessage msg = message();
        when(rewardService.grantPoints(msg)).thenReturn(false);

        consumer.onOrderPaid(msg, channel, 8L);

        verify(channel).basicAck(8L, false);
        verify(channel, never()).basicNack(anyLong(), anyBoolean(), anyBoolean());
    }

    @Test
    void dbFailureNacksWithRequeueTrue() throws Exception {
        OrderPaidMessage msg = message();
        when(rewardService.grantPoints(msg)).thenThrow(new RuntimeException("db down"));

        consumer.onOrderPaid(msg, channel, 9L);

        verify(channel).basicNack(9L, false, true);
        verify(channel, never()).basicAck(anyLong(), anyBoolean());
    }
}
