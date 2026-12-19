package com.milktea.planet.task;

import com.milktea.planet.service.OrderService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class OrderTimeoutTask {

    private static final Logger log = LoggerFactory.getLogger(OrderTimeoutTask.class);
    private static final int PAY_TIMEOUT_MINUTES = 30;

    private final OrderService orderService;

    public OrderTimeoutTask(OrderService orderService) {
        this.orderService = orderService;
    }

    /** 每分钟扫描一次，取消超过 30 分钟未支付的订单并回补库存 */
    @Scheduled(cron = "0 */1 * * * ?", zone = "Asia/Shanghai")
    public void cancelTimeoutOrders() {
        try {
            orderService.cancelTimeoutOrders(PAY_TIMEOUT_MINUTES);
        } catch (Exception e) {
            log.error("超时订单扫描任务异常", e);
        }
    }
}
