package com.milktea.planet.config;

import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.Queue;
import org.springframework.context.annotation.Bean;

import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class RabbitConfigTest {

    @Test
    void printQueueAndBindingsAreRemoved() {
        assertThrows(NoSuchFieldException.class, () -> RabbitConfig.class.getDeclaredField("PRINT_QUEUE"));
        List<String> beanMethods = Arrays.stream(RabbitConfig.class.getDeclaredMethods())
                .filter(m -> m.isAnnotationPresent(Bean.class))
                .map(Method::getName)
                .toList();
        assertTrue(beanMethods.stream().noneMatch(name -> name.toLowerCase().contains("print")),
                "不应再注册 print 相关队列/绑定：" + beanMethods);
    }

    @Test
    void couponAndPointsTopologyKept() {
        RabbitConfig config = new RabbitConfig();

        Queue coupon = config.couponQueue();
        Queue points = config.pointsQueue();
        Queue dlq = config.orderDlq();
        assertEquals("milktea.coupon.queue", coupon.getName());
        assertEquals("milktea.points.queue", points.getName());
        assertEquals("milktea.order.dlq", dlq.getName());
        assertEquals("milktea.order.dlx", coupon.getArguments().get("x-dead-letter-exchange"));
        assertEquals("dlq.coupon", coupon.getArguments().get("x-dead-letter-routing-key"));
        assertEquals("dlq.points", points.getArguments().get("x-dead-letter-routing-key"));

        Binding couponBinding = config.couponBinding();
        Binding pointsBinding = config.pointsBinding();
        assertEquals("milktea.order.exchange", couponBinding.getExchange());
        assertEquals("order.paid", couponBinding.getRoutingKey());
        assertEquals("milktea.coupon.queue", couponBinding.getDestination());
        assertEquals("milktea.order.exchange", pointsBinding.getExchange());
        assertEquals("order.paid", pointsBinding.getRoutingKey());
        assertEquals("milktea.points.queue", pointsBinding.getDestination());

        assertEquals("milktea.order.dlx", config.couponDlqBinding().getExchange());
        assertEquals("dlq.coupon", config.couponDlqBinding().getRoutingKey());
        assertEquals("milktea.order.dlx", config.pointsDlqBinding().getExchange());
        assertEquals("dlq.points", config.pointsDlqBinding().getRoutingKey());
    }
}
