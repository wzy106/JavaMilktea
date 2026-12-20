package com.milktea.planet.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Supplier;

/**
 * 定时任务分布式锁（ShedLock 风格的轻量 Redis 实现，无需额外依赖）：
 * - SET NX EX 抢占锁，释放时用 Lua 比对持有者值再删除，避免误删他人锁；
 * - Redis 不可用时 fail-open（方法仍执行，依赖任务自身的幂等/条件更新兜底）。
 */
@Service
public class SchedulerLockService {

    private static final Logger log = LoggerFactory.getLogger(SchedulerLockService.class);
    private static final DefaultRedisScript<Long> RELEASE_SCRIPT = new DefaultRedisScript<>(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
                    + "return redis.call('del', KEYS[1]) else return 0 end",
            Long.class);

    private final StringRedisTemplate redis;
    private final String instanceId = UUID.randomUUID().toString();

    public SchedulerLockService(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public boolean tryLock(String lockKey, Duration ttl) {
        try {
            return Boolean.TRUE.equals(redis.opsForValue().setIfAbsent(lockKey, instanceId, ttl));
        } catch (Exception e) {
            log.warn("Redis 分布式锁不可用，fail-open 执行：lock={}, error={}", lockKey, e.getMessage());
            return true;
        }
    }

    public void unlock(String lockKey) {
        try {
            redis.execute(RELEASE_SCRIPT, List.of(lockKey), instanceId);
        } catch (Exception e) {
            log.warn("释放分布式锁失败（等待 TTL 自动过期）：lock={}, error={}", lockKey, e.getMessage());
        }
    }

    /** 获取到锁才执行 action；未获取锁返回 Optional.empty()。 */
    public <T> Optional<T> executeWithLock(String lockKey, Duration ttl, Supplier<T> action) {
        if (!tryLock(lockKey, ttl)) {
            log.debug("未获取到分布式锁，跳过本轮：{}", lockKey);
            return Optional.empty();
        }
        try {
            return Optional.ofNullable(action.get());
        } finally {
            unlock(lockKey);
        }
    }
}
