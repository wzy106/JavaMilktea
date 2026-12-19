package com.milktea.planet.mq;

import com.milktea.planet.config.RabbitConfig;
import com.milktea.planet.mapper.CouponMapper;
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
import java.time.LocalDateTime;

@Component
public class CouponConsumer {

    private static final Logger log = LoggerFactory.getLogger(CouponConsumer.class);

    private final StringRedisTemplate redis;
    private final CouponMapper couponMapper;

    public CouponConsumer(StringRedisTemplate redis, CouponMapper couponMapper) {
        this.redis = redis;
        this.couponMapper = couponMapper;
    }

    @RabbitListener(queues = RabbitConfig.COUPON_QUEUE)
    public void onOrderPaid(OrderPaidMessage msg,
                            Channel channel,
                            @Header(AmqpHeaders.DELIVERY_TAG) long deliveryTag) throws IOException {
        String idempotentKey = "mq:consumed:coupon:" + msg.getMessageId();
        try {
            Boolean firstTime = redis.opsForValue().setIfAbsent(idempotentKey, "1", Duration.ofHours(24));
            if (!Boolean.TRUE.equals(firstTime)) {
                log.info("优惠券消息重复，忽略：{}", msg.getMessageId());
                channel.basicAck(deliveryTag, false);
                return;
            }

            long amountCents = (msg.getTotalCents() != null && msg.getTotalCents() >= 3000) ? 500L : 300L;
            couponMapper.insertIgnore(msg.getMemberId(), msg.getOrderId(), "PAID_GIFT", amountCents,
                    LocalDateTime.now().plusDays(30));
            log.info("支付成功发券：orderNo={}, memberId={}, amountCents={}",
                    msg.getOrderNo(), msg.getMemberId(), amountCents);

            channel.basicAck(deliveryTag, false);
        } catch (Exception e) {
            log.error("发券处理失败，messageId={}，转入死信队列", msg != null ? msg.getMessageId() : "null", e);
            try {
                redis.delete(idempotentKey);
            } catch (Exception ignored) {
            }
            channel.basicNack(deliveryTag, false, false);
        }
    }
}
