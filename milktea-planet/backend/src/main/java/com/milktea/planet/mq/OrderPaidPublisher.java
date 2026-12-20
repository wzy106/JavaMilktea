package com.milktea.planet.mq;

import com.milktea.planet.entity.Order;
import com.milktea.planet.service.OutboxService;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/**
 * 订单支付事件发布入口（事务性 Outbox 模式）：
 * enqueueOrderPaid 与订单状态更新在同一数据库事务内写入 outbox_message；
 * 事务提交后提交到 notifyExecutor 异步尝试投递（不阻塞支付响应），
 * 若失败/进程崩溃则由 OutboxRelayTask 定时补偿重试。
 */
@Component
public class OrderPaidPublisher {

    private final OutboxService outboxService;
    private final ThreadPoolTaskExecutor notifyExecutor;

    public OrderPaidPublisher(OutboxService outboxService,
                              @Qualifier("notifyExecutor") ThreadPoolTaskExecutor notifyExecutor) {
        this.outboxService = outboxService;
        this.notifyExecutor = notifyExecutor;
    }

    /** 在支付事务内写 Outbox；事务提交后异步立即尝试投递一次（无事务时立即异步提交） */
    public void publishAfterCommit(Order order) {
        String messageId = outboxService.enqueueOrderPaid(order);
        Runnable submit = () -> notifyExecutor.execute(() -> outboxService.dispatchByMessageId(messageId));
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    submit.run();
                }
            });
        } else {
            submit.run();
        }
    }
}
