package com.milktea.planet.task;

import com.milktea.planet.service.OutboxService;
import com.milktea.planet.service.SchedulerLockService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Optional;

@Component
public class OutboxRelayTask {

    private static final Logger log = LoggerFactory.getLogger(OutboxRelayTask.class);

    private final OutboxService outboxService;
    private final SchedulerLockService schedulerLockService;

    public OutboxRelayTask(OutboxService outboxService, SchedulerLockService schedulerLockService) {
        this.outboxService = outboxService;
        this.schedulerLockService = schedulerLockService;
    }

    /** 每 5 秒扫描到期的 PENDING Outbox 消息并尝试投递（多实例由 Redis 锁防重） */
    @Scheduled(fixedDelayString = "${outbox.relay-interval-ms:5000}")
    public void relay() {
        try {
            Optional<Integer> processed = schedulerLockService.executeWithLock(
                    "milktea:lock:outbox-relay", Duration.ofSeconds(10), outboxService::relayDue);
            if (processed.orElse(0) > 0) {
                log.info("Outbox 中继补偿本轮处理 {} 条", processed.get());
            }
        } catch (Exception e) {
            log.error("Outbox 补偿任务异常", e);
        }
    }
}
