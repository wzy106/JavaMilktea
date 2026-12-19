package com.milktea.planet.mq;

import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.entity.Order;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.LocalDateTime;
import java.util.UUID;

@Component
public class OrderPaidPublisher {

    private static final Logger log = LoggerFactory.getLogger(OrderPaidPublisher.class);

    private final RabbitTemplate rabbitTemplate;

    public OrderPaidPublisher(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    /** 在当前数据库事务提交成功后发送 MQ 事件；无事务时立即发送 */
    public void publishAfterCommit(Order order) {
        Runnable task = () -> publish(order);
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    task.run();
                }
            });
        } else {
            task.run();
        }
    }

    private void publish(Order order) {
        OrderPaidMessage msg = new OrderPaidMessage();
        msg.setMessageId(UUID.randomUUID().toString());
        msg.setOrderId(order.getId());
        msg.setOrderNo(order.getOrderNo());
        msg.setMemberId(order.getMemberId());
        msg.setTotalCents(order.getTotalCents());
        msg.setPaidAt(LocalDateTime.now().toString());
        try {
            rabbitTemplate.convertAndSend(
                    RabbitConfig.ORDER_EXCHANGE,
                    RabbitConfig.ORDER_PAID_ROUTING_KEY,
                    msg,
                    message -> {
                        message.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                        message.getMessageProperties().setMessageId(msg.getMessageId());
                        return message;
                    });
            log.info("已发送订单支付成功消息：orderNo={}, messageId={}", msg.getOrderNo(), msg.getMessageId());
        } catch (Exception e) {
            log.error("发送订单支付消息失败：orderNo={}，需依赖本地消息表/补偿任务重试", order.getOrderNo(), e);
        }
    }
}
