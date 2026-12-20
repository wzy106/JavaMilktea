package com.milktea.planet.task;

import com.milktea.planet.service.OrderService;
import com.milktea.planet.service.SchedulerLockService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;

@Component
public class OrderTimeoutTask {

    private static final Logger log = LoggerFactory.getLogger(OrderTimeoutTask.class);
    private static final int PAY_TIMEOUT_MINUTES = 30;
    private static final String LOCK_KEY = "milktea:lock:order-timeout";

    private final OrderService orderService;
    private final SchedulerLockService schedulerLockService;

    public OrderTimeoutTask(OrderService orderService, SchedulerLockService schedulerLockService) {
        this.orderService = orderService;
        this.schedulerLockService = schedulerLockService;
    }

    /** 每分钟扫描一次，取消超过 30 分钟未支付的订单并回补库存；多实例由 Redis 锁防重 */
    @Scheduled(cron = "0 */1 * * * ?", zone = "Asia/Shanghai")
    public void cancelTimeoutOrders() {
        try {
            schedulerLockService.executeWithLock(LOCK_KEY, Duration.ofSeconds(55),
                    () -> orderService.cancelTimeoutOrders(PAY_TIMEOUT_MINUTES));
        } catch (Exception e) {
            log.error("超时订单扫描任务异常", e);
        }
    }
}
