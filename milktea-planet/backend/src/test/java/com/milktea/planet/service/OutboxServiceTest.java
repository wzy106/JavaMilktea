package com.milktea.planet.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OutboxMessage;
import com.milktea.planet.mapper.OutboxMapper;
import com.milktea.planet.mq.OrderPaidMessage;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.amqp.AmqpException;
import org.springframework.amqp.core.MessagePostProcessor;
import org.springframework.amqp.rabbit.core.RabbitTemplate;

import java.time.LocalDateTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class OutboxServiceTest {

    private OutboxMapper mapper;
    private RabbitTemplate rabbitTemplate;
    private ObjectMapper objectMapper;
    private OutboxService service;

    @BeforeEach
    void setUp() {
        mapper = mock(OutboxMapper.class);
        rabbitTemplate = mock(RabbitTemplate.class);
        objectMapper = new ObjectMapper();
        service = new OutboxService(mapper, rabbitTemplate, objectMapper, 5, 5, 20);
    }

    private OutboxMessage pendingRow(long id, int retry) throws Exception {
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId("msg-" + id);
        msg.setOrderId(100L + id);
        msg.setOrderNo("MT" + id);
        msg.setMemberId(1L);
        msg.setTotalCents(3100L);
        OutboxMessage row = new OutboxMessage();
        row.setId(id);
        row.setMessageId(msg.getMessageId());
        row.setExchange("milktea.order.exchange");
        row.setRoutingKey("order.paid");
        row.setPayload(objectMapper.writeValueAsString(msg));
        row.setStatus("PENDING");
        row.setRetryCount(retry);
        return row;
    }

    @Test
    void enqueueWritesPendingRowWithSerializedPayload() {
        doAnswer(invocation -> {
            OutboxMessage row = invocation.getArgument(0);
            row.setId(1L);
            return 1;
        }).when(mapper).insert(any(OutboxMessage.class));

        Order order = new Order();
        order.setId(9L);
        order.setOrderNo("MT20261220");
        order.setMemberId(2L);
        order.setTotalCents(3100L);

        String messageId = service.enqueueOrderPaid(order);

        assertNotNull(messageId);
        ArgumentCaptor<OutboxMessage> captor = ArgumentCaptor.forClass(OutboxMessage.class);
        verify(mapper).insert(captor.capture());
        OutboxMessage row = captor.getValue();
        assertEquals(messageId, row.getMessageId());
        assertEquals("PENDING", row.getStatus());
        assertEquals(0, row.getRetryCount());
        assertNotNull(row.getNextRetryAt());
        assertTrue(row.getPayload().contains("MT20261220"));
        assertTrue(row.getPayload().contains(messageId));
    }

    @Test
    void dispatchSuccessPublishesAndMarksSent() throws Exception {
        OutboxMessage row = pendingRow(1L, 0);
        when(mapper.selectByMessageId("msg-1")).thenReturn(row);

        service.dispatchByMessageId("msg-1");

        verify(rabbitTemplate).convertAndSend(eq("milktea.order.exchange"), eq("order.paid"),
                any(OrderPaidMessage.class), any(MessagePostProcessor.class));
        verify(mapper).markSent(1L);
    }

    @Test
    void dispatchFailureSchedulesRetryWithBackoff() throws Exception {
        OutboxMessage row = pendingRow(2L, 0);
        doThrow(new AmqpException("broker down")).when(rabbitTemplate)
                .convertAndSend(anyString(), anyString(), any(Object.class), any(MessagePostProcessor.class));

        boolean ok = service.dispatch(row);

        assertFalse(ok);
        ArgumentCaptor<LocalDateTime> next = ArgumentCaptor.forClass(LocalDateTime.class);
        verify(mapper).markFailed(eq(2L), eq("PENDING"), eq(1), next.capture());
        assertNotNull(next.getValue());
        assertTrue(next.getValue().isAfter(LocalDateTime.now().plusSeconds(3)));
        verify(mapper, times(0)).markSent(any());
    }

    @Test
    void dispatchFailureMarksFailedAfterMaxRetries() throws Exception {
        OutboxMessage row = pendingRow(3L, 4); // 下一次即第 5 次，达到 maxRetries=5
        doThrow(new AmqpException("broker down")).when(rabbitTemplate)
                .convertAndSend(anyString(), anyString(), any(Object.class), any(MessagePostProcessor.class));

        assertFalse(service.dispatch(row));
        verify(mapper).markFailed(eq(3L), eq("FAILED"), eq(5), isNull());
    }

    @Test
    void backoffExponentialAndCapped() {
        assertEquals(5L, service.backoffSeconds(1));
        assertEquals(10L, service.backoffSeconds(2));
        assertEquals(20L, service.backoffSeconds(3));
        assertEquals(40L, service.backoffSeconds(4));
        assertEquals(300L, service.backoffSeconds(10));
    }

    @Test
    void relayDueProcessesAllDueMessages() throws Exception {
        when(mapper.selectDuePending(any(LocalDateTime.class), eq(20)))
                .thenReturn(List.of(pendingRow(10L, 0), pendingRow(11L, 2)));

        int processed = service.relayDue();

        assertEquals(2, processed);
        verify(mapper).markSent(10L);
        verify(mapper).markSent(11L);
        verify(mapper, times(2)).markSent(any());
        verify(mapper, times(0)).markFailed(any(), anyString(), anyInt(), any());
    }
}
