package com.milktea.planet.config;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.ExchangeBuilder;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.amqp.support.converter.MessageConverter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class RabbitConfig {

    public static final String ORDER_EXCHANGE = "milktea.order.exchange";
    public static final String ORDER_PAID_ROUTING_KEY = "order.paid";

    public static final String COUPON_QUEUE = "milktea.coupon.queue";
    public static final String POINTS_QUEUE = "milktea.points.queue";
    public static final String PRINT_QUEUE = "milktea.print.queue";

    public static final String ORDER_DLX = "milktea.order.dlx";
    public static final String ORDER_DLQ = "milktea.order.dlq";

    @Bean
    public MessageConverter jacksonMessageConverter() {
        return new Jackson2JsonMessageConverter();
    }

    @Bean
    public TopicExchange orderExchange() {
        return ExchangeBuilder.topicExchange(ORDER_EXCHANGE).durable(true).build();
    }

    @Bean
    public Queue couponQueue() {
        return QueueBuilder.durable(COUPON_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.coupon")
                .build();
    }

    @Bean
    public Queue pointsQueue() {
        return QueueBuilder.durable(POINTS_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.points")
                .build();
    }

    @Bean
    public Queue printQueue() {
        return QueueBuilder.durable(PRINT_QUEUE)
                .deadLetterExchange(ORDER_DLX)
                .deadLetterRoutingKey("dlq.print")
                .build();
    }

    @Bean
    public Binding couponBinding() {
        return BindingBuilder.bind(couponQueue()).to(orderExchange()).with(ORDER_PAID_ROUTING_KEY);
    }

    @Bean
    public Binding pointsBinding() {
        return BindingBuilder.bind(pointsQueue()).to(orderExchange()).with(ORDER_PAID_ROUTING_KEY);
    }

    @Bean
    public Binding printBinding() {
        return BindingBuilder.bind(printQueue()).to(orderExchange()).with(ORDER_PAID_ROUTING_KEY);
    }

    @Bean
    public DirectExchange orderDlx() {
        return ExchangeBuilder.directExchange(ORDER_DLX).durable(true).build();
    }

    @Bean
    public Queue orderDlq() {
        return QueueBuilder.durable(ORDER_DLQ).build();
    }

    @Bean
    public Binding couponDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.coupon");
    }

    @Bean
    public Binding pointsDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.points");
    }

    @Bean
    public Binding printDlqBinding() {
        return BindingBuilder.bind(orderDlq()).to(orderDlx()).with("dlq.print");
    }
}
