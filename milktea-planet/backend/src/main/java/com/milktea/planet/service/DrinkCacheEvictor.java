package com.milktea.planet.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * 饮品缓存失效组件（key: milktea:drink:{id}）：
 * - 存在活动事务同步时，注册 afterCommit 再删除缓存，避免事务提交前删缓存后被并发读回填旧值；
 * - 无事务时立即删除；
 * - 删除失败只告警，不影响业务主流程；只删除对应饮品 key，不触碰其他 key。
 */
@Component
public class DrinkCacheEvictor {

    private static final Logger log = LoggerFactory.getLogger(DrinkCacheEvictor.class);

    public static final String DRINK_KEY_PREFIX = "milktea:drink:";

    private final StringRedisTemplate redis;

    public DrinkCacheEvictor(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public void evict(Long drinkId) {
        if (drinkId != null) {
            evictAll(List.of(drinkId));
        }
    }

    /** 批量失效（去重）；事务提交后统一删除。 */
    public void evictAll(Collection<Long> drinkIds) {
        if (drinkIds == null || drinkIds.isEmpty()) {
            return;
        }
        Set<String> keys = new LinkedHashSet<>();
        for (Long drinkId : drinkIds) {
            if (drinkId != null && drinkId > 0) {
                keys.add(DRINK_KEY_PREFIX + drinkId);
            }
        }
        if (keys.isEmpty()) {
            return;
        }
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    deleteKeys(keys);
                }
            });
        } else {
            deleteKeys(keys);
        }
    }

    private void deleteKeys(Collection<String> keys) {
        try {
            redis.delete(keys);
        } catch (Exception e) {
            log.warn("删除饮品缓存失败，keys={}：{}", keys, e.getMessage());
        }
    }
}
