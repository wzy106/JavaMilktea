package com.milktea.planet.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OutboxMessage;
import com.milktea.planet.mapper.OutboxMapper;
import com.milktea.planet.mq.OrderPaidMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

/**
 * 事务性本地消息表（Outbox，第 19/36 课）：
 * - 支付事务内写入 outbox_message（与订单状态同事务原子提交）；
 * - 事务提交后立即尝试投递；失败/进程崩溃由 OutboxRelayTask 定时扫描补偿；
 * - 消费端仍保持幂等（Redis + DB 唯一索引）；语义为 at-least-once。
 */
@Service
public class OutboxService {

    private static final Logger log = LoggerFactory.getLogger(OutboxService.class);

    private final OutboxMapper outboxMapper;
    private final RabbitTemplate rabbitTemplate;
    private final ObjectMapper objectMapper;
    private final int maxRetries;
    private final long retryBaseSeconds;
    private final int batchSize;

    public OutboxService(OutboxMapper outboxMapper,
                         RabbitTemplate rabbitTemplate,
                         ObjectMapper objectMapper,
                         @Value("${outbox.max-retries:5}") int maxRetries,
                         @Value("${outbox.retry-base-seconds:5}") long retryBaseSeconds,
                         @Value("${outbox.relay-batch-size:20}") int batchSize) {
        this.outboxMapper = outboxMapper;
        this.rabbitTemplate = rabbitTemplate;
        this.objectMapper = objectMapper;
        this.maxRetries = Math.max(1, maxRetries);
        this.retryBaseSeconds = Math.max(1L, retryBaseSeconds);
        this.batchSize = Math.max(1, batchSize);
    }

    /** 在当前（支付）事务内写入 Outbox 记录，返回 messageId。 */
    public String enqueueOrderPaid(Order order) {
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId(UUID.randomUUID().toString());
        msg.setOrderId(order.getId());
        msg.setOrderNo(order.getOrderNo());
        msg.setMemberId(order.getMemberId());
        msg.setTotalCents(order.getTotalCents());
        msg.setPaidAt(LocalDateTime.now().toString());

        String payload;
        try {
            payload = objectMapper.writeValueAsString(msg);
        } catch (Exception e) {
            // 序列化失败需要让支付事务回滚，避免“已支付但无事件记录”
            throw new IllegalStateException("订单支付事件序列化失败", e);
        }

        OutboxMessage row = new OutboxMessage();
        row.setMessageId(msg.getMessageId());
        row.setExchange(RabbitConfig.ORDER_EXCHANGE);
        row.setRoutingKey(RabbitConfig.ORDER_PAID_ROUTING_KEY);
        row.setPayload(payload);
        row.setStatus("PENDING");
        row.setRetryCount(0);
        row.setNextRetryAt(LocalDateTime.now());
        outboxMapper.insert(row);
        log.info("Outbox 已记录订单支付事件：orderNo={}, messageId={}, id={}",
                msg.getOrderNo(), msg.getMessageId(), row.getId());
        return msg.getMessageId();
    }

    /** 事务提交后立即投递一次（失败仅记录状态，由定时中继补偿）。 */
    public void dispatchByMessageId(String messageId) {
        try {
            OutboxMessage row = outboxMapper.selectByMessageId(messageId);
            if (row != null) {
                dispatch(row);
            }
        } catch (Exception e) {
            log.error("Outbox 立即投递查询失败：messageId={}", messageId, e);
        }
    }

    /** 定时中继：扫描到期的 PENDING 消息并尝试投递，返回本轮处理条数。 */
    public int relayDue() {
        List<OutboxMessage> due = outboxMapper.selectDuePending(LocalDateTime.now(), batchSize);
        int processed = 0;
        for (OutboxMessage row : due) {
            dispatch(row);
            processed++;
        }
        return processed;
    }

    /** 发送单条 Outbox 消息；成功标记 SENT，失败按指数退避更新重试时间/次数，超过上限标记 FAILED。 */
    public boolean dispatch(OutboxMessage row) {
        if (row == null || !"PENDING".equals(row.getStatus())) {
            return false;
        }
        try {
            OrderPaidMessage payload = objectMapper.readValue(row.getPayload(), OrderPaidMessage.class);
            rabbitTemplate.convertAndSend(row.getExchange(), row.getRoutingKey(), payload, message -> {
                message.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                message.getMessageProperties().setMessageId(row.getMessageId());
                return message;
            });
            outboxMapper.markSent(row.getId());
            log.info("Outbox 消息投递成功：messageId={}, orderNo={}, retry={}",
                    row.getMessageId(), payload.getOrderNo(), row.getRetryCount());
            return true;
        } catch (Exception e) {
            int retry = (row.getRetryCount() == null ? 0 : row.getRetryCount()) + 1;
            boolean exhausted = retry >= maxRetries;
            String nextStatus = exhausted ? "FAILED" : "PENDING";
            LocalDateTime nextRetryAt = exhausted ? null : LocalDateTime.now().plusSeconds(backoffSeconds(retry));
            try {
                outboxMapper.markFailed(row.getId(), nextStatus, retry, nextRetryAt);
            } catch (Exception dbEx) {
                log.error("Outbox 更新失败状态异常：id={}", row.getId(), dbEx);
            }
            log.error("Outbox 消息投递失败：messageId={}, retry={}/{}, status={}, nextRetryAt={}, error={}",
                    row.getMessageId(), retry, maxRetries, nextStatus, nextRetryAt, e.getMessage());
            return false;
        }
    }

    /** 指数退避秒数：base * 2^(retry-1)，上限 300 秒。 */
    long backoffSeconds(int retry) {
        int shift = Math.max(0, Math.min(retry - 1, 6));
        long delay = retryBaseSeconds * (1L << shift);
        return Math.min(300L, Math.max(1L, delay));
    }
}
