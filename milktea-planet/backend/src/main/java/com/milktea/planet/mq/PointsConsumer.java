package com.milktea.planet.mq;

import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.service.OrderPaidRewardService;
import com.rabbitmq.client.Channel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.support.AmqpHeaders;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

import java.io.IOException;

/**
 * 支付成功加积分消费者：
 * - 幂等由数据库唯一索引（points_log.uk_points_message）+ 同事务的 OrderPaidRewardService 保证；
 * - 不再在关键路径使用 Redis 去重（Redis 异常不会导致消息被丢弃）；
 * - 成功/重复均 ack；业务或数据库异常 nack 且 requeue=true，交由 RabbitMQ 重新投递，避免进无人消费的 DLQ。
 *   注意：requeue=true 意味着持续失败的「毒消息」会被反复重投，生产环境建议结合重试次数上限
 *   或人工监控/死信路由处理，此处优先保证不丢消息。
 */
@Component
public class PointsConsumer {

    private static final Logger log = LoggerFactory.getLogger(PointsConsumer.class);

    private final OrderPaidRewardService rewardService;

    public PointsConsumer(OrderPaidRewardService rewardService) {
        this.rewardService = rewardService;
    }

    @RabbitListener(queues = RabbitConfig.POINTS_QUEUE)
    public void onOrderPaid(OrderPaidMessage msg,
                            Channel channel,
                            @Header(AmqpHeaders.DELIVERY_TAG) long deliveryTag) throws IOException {
        try {
            rewardService.grantPoints(msg);
            channel.basicAck(deliveryTag, false);
        } catch (Exception e) {
            log.error("积分处理失败，messageId={}，重新入队等待重试",
                    msg != null ? msg.getMessageId() : "null", e);
            channel.basicNack(deliveryTag, false, true);
        }
    }
}
