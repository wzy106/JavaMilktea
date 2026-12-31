package com.milktea.planet.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.entity.Order;
import com.milktea.planet.entity.OutboxMessage;
import com.milktea.planet.mapper.OutboxMapper;
import com.milktea.planet.mq.OrderPaidMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.AmqpException;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.core.ReturnedMessage;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 事务性本地消息表（Outbox，第 19/36 课）：
 * - 支付事务内写入 outbox_message（与订单状态同事务原子提交）；
 * - 事务提交后立即尝试投递；失败/进程崩溃由 OutboxRelayTask 定时扫描补偿；
 * - 消费端保持幂等（DB 唯一索引）；语义为 at-least-once。
 *
 * 发布确认（publisher confirm + returns，application.yml 已配置 correlated / mandatory）：
 * - 每次发送使用唯一 correlationId，发送后在内存 map 注册待确认状态；
 * - 只有「broker ack 且消息未被退回（routable）」才标记 SENT；
 * - broker nack / 消息 returned / 等待 confirm 超时 / 发送异常，一律走失败逻辑：
 *   指数退避重试，达到 maxRetries 标记 FAILED；
 * - RabbitMQ 对 mandatory 不可路由消息先回 basic.return 再回 basic.ack，returns 回调只记录
 *   returned 状态，由等待 confirm 的线程统一判定；回调只处理本服务注册过的 correlationId。
 */
@Service
public class OutboxService {

    private static final Logger log = LoggerFactory.getLogger(OutboxService.class);
    private static final long DEFAULT_CONFIRM_TIMEOUT_MS = 5000L;

    private final OutboxMapper outboxMapper;
    private final RabbitTemplate rabbitTemplate;
    private final ObjectMapper objectMapper;
    private final int maxRetries;
    private final long retryBaseSeconds;
    private final int batchSize;
    private final long confirmTimeoutMs;

    /** 本次服务发起的待确认投递：key = 唯一 correlationId，避免并发 dispatch 相互串扰 */
    private final Map<String, PendingDelivery> pendingDeliveries = new ConcurrentHashMap<>();

    /** 兼容现有调用方/单元测试的构造器（confirm 超时默认 5 秒） */
    public OutboxService(OutboxMapper outboxMapper,
                         RabbitTemplate rabbitTemplate,
                         ObjectMapper objectMapper,
                         int maxRetries,
                         long retryBaseSeconds,
                         int batchSize) {
        this(outboxMapper, rabbitTemplate, objectMapper, maxRetries, retryBaseSeconds, batchSize,
                DEFAULT_CONFIRM_TIMEOUT_MS);
    }

    @Autowired
    public OutboxService(OutboxMapper outboxMapper,
                         RabbitTemplate rabbitTemplate,
                         ObjectMapper objectMapper,
                         @Value("${outbox.max-retries:5}") int maxRetries,
                         @Value("${outbox.retry-base-seconds:5}") long retryBaseSeconds,
                         @Value("${outbox.relay-batch-size:20}") int batchSize,
                         @Value("${outbox.confirm-timeout-ms:5000}") long confirmTimeoutMs) {
        this.outboxMapper = outboxMapper;
        this.rabbitTemplate = rabbitTemplate;
        this.objectMapper = objectMapper;
        this.maxRetries = Math.max(1, maxRetries);
        this.retryBaseSeconds = Math.max(1L, retryBaseSeconds);
        this.batchSize = Math.max(1, batchSize);
        this.confirmTimeoutMs = confirmTimeoutMs > 0 ? confirmTimeoutMs : DEFAULT_CONFIRM_TIMEOUT_MS;
        registerPublisherCallbacks();
    }

    /** 注册 broker confirm 与 returns 回调；未在本 map 中的 correlationId 直接忽略。 */
    private void registerPublisherCallbacks() {
        rabbitTemplate.setConfirmCallback((correlationData, ack, cause) -> {
            if (correlationData == null || correlationData.getId() == null) {
                return;
            }
            PendingDelivery pending = pendingDeliveries.get(correlationData.getId());
            if (pending == null) {
                return;   // 非本服务发起，或已超时/完成并清理
            }
            pending.confirmFuture.complete(new CorrelationData.Confirm(ack, cause));
        });
        rabbitTemplate.setReturnsCallback(returned -> {
            String correlationId = extractCorrelationId(returned);
            if (correlationId == null) {
                return;
            }
            PendingDelivery pending = pendingDeliveries.get(correlationId);
            if (pending == null) {
                return;
            }
            pending.markReturned(returned);
        });
    }

    private static String extractCorrelationId(ReturnedMessage returned) {
        if (returned == null || returned.getMessage() == null
                || returned.getMessage().getMessageProperties() == null) {
            return null;
        }
        MessageProperties props = returned.getMessage().getMessageProperties();
        return props.getCorrelationId() != null ? props.getCorrelationId() : props.getMessageId();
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

    /**
     * 发送单条 Outbox 消息并等待发布确认；成功标记 SENT，
     * nack / returned / 超时 / 异常按指数退避更新重试时间/次数，超过上限标记 FAILED。
     */
    public boolean dispatch(OutboxMessage row) {
        if (row == null || !"PENDING".equals(row.getStatus())) {
            return false;
        }
        String correlationId = UUID.randomUUID().toString();
        PendingDelivery pending = new PendingDelivery();
        pendingDeliveries.put(correlationId, pending);
        try {
            OrderPaidMessage payload = objectMapper.readValue(row.getPayload(), OrderPaidMessage.class);
            CorrelationData correlationData = new CorrelationData(correlationId);
            rabbitTemplate.convertAndSend(row.getExchange(), row.getRoutingKey(), payload, message -> {
                message.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                message.getMessageProperties().setMessageId(row.getMessageId());
                message.getMessageProperties().setCorrelationId(correlationId);
                return message;
            }, correlationData);

            CorrelationData.Confirm confirm = pending.confirmFuture.get(confirmTimeoutMs, TimeUnit.MILLISECONDS);
            if (!confirm.isAck()) {
                throw new AmqpException("broker nack：messageId=" + row.getMessageId()
                        + ", cause=" + confirm.getReason());
            }
            if (pending.isReturned()) {
                throw new AmqpException("消息无法路由被退回（returned）：messageId=" + row.getMessageId()
                        + ", " + pending.getReturnDescription());
            }
            outboxMapper.markSent(row.getId());
            log.info("Outbox 消息投递确认成功：messageId={}, orderNo={}, retry={}, correlationId={}",
                    row.getMessageId(), payload.getOrderNo(), row.getRetryCount(), correlationId);
            return true;
        } catch (Exception e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            handleFailure(row, e);
            return false;
        } finally {
            pendingDeliveries.remove(correlationId);
        }
    }

    private void handleFailure(OutboxMessage row, Exception e) {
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
    }

    /** 指数退避秒数：base * 2^(retry-1)，上限 300 秒。 */
    long backoffSeconds(int retry) {
        int shift = Math.max(0, Math.min(retry - 1, 6));
        long delay = retryBaseSeconds * (1L << shift);
        return Math.min(300L, Math.max(1L, delay));
    }

    /** 单次投递的确认状态（confirm 与 return 可能先于/后于彼此到达，由等待线程统一判定） */
    private static final class PendingDelivery {
        private final CompletableFuture<CorrelationData.Confirm> confirmFuture = new CompletableFuture<>();
        private final AtomicBoolean returned = new AtomicBoolean(false);
        private volatile String returnDescription;

        void markReturned(ReturnedMessage returnedMessage) {
            this.returnDescription = "replyCode=" + returnedMessage.getReplyCode()
                    + ", replyText=" + returnedMessage.getReplyText()
                    + ", exchange=" + returnedMessage.getExchange()
                    + ", routingKey=" + returnedMessage.getRoutingKey();
            this.returned.set(true);
        }

        boolean isReturned() {
            return returned.get();
        }

        String getReturnDescription() {
            return returnDescription;
        }
    }
}
