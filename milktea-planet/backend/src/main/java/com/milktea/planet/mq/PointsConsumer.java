package com.milktea.planet.mq;

import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.mapper.MemberMapper;
import com.milktea.planet.mapper.PointsLogMapper;
import com.rabbitmq.client.Channel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.support.AmqpHeaders;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.messaging.handler.annotation.Header;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.time.Duration;

@Component
public class PointsConsumer {

    private static final Logger log = LoggerFactory.getLogger(PointsConsumer.class);

    private final StringRedisTemplate redis;
    private final PointsLogMapper pointsLogMapper;
    private final MemberMapper memberMapper;

    public PointsConsumer(StringRedisTemplate redis, PointsLogMapper pointsLogMapper, MemberMapper memberMapper) {
        this.redis = redis;
        this.pointsLogMapper = pointsLogMapper;
        this.memberMapper = memberMapper;
    }

    @RabbitListener(queues = RabbitConfig.POINTS_QUEUE)
    public void onOrderPaid(OrderPaidMessage msg,
                            Channel channel,
                            @Header(AmqpHeaders.DELIVERY_TAG) long deliveryTag) throws IOException {
        String idempotentKey = "mq:consumed:points:" + msg.getMessageId();
        try {
            Boolean firstTime = redis.opsForValue().setIfAbsent(idempotentKey, "1", Duration.ofHours(24));
            if (!Boolean.TRUE.equals(firstTime)) {
                log.info("积分消息重复，忽略：{}", msg.getMessageId());
                channel.basicAck(deliveryTag, false);
                return;
            }

            int delta = msg.getTotalCents() == null ? 0 : (int) (msg.getTotalCents() / 100);
            if (delta > 0) {
                // 流水表唯一索引兜底幂等；只有真正插入流水成功才给会员加分
                int inserted = pointsLogMapper.insertIgnore(msg.getMemberId(), msg.getOrderId(),
                        msg.getMessageId(), delta, "订单支付奖励");
                if (inserted > 0) {
                    memberMapper.addPoints(msg.getMemberId(), delta);
                }
            }
            log.info("支付成功加积分：orderNo={}, memberId={}, delta={}",
                    msg.getOrderNo(), msg.getMemberId(), delta);

            channel.basicAck(deliveryTag, false);
        } catch (Exception e) {
            log.error("积分处理失败，messageId={}，转入死信队列", msg != null ? msg.getMessageId() : "null", e);
            try {
                redis.delete(idempotentKey);
            } catch (Exception ignored) {
            }
            channel.basicNack(deliveryTag, false, false);
        }
    }
}
