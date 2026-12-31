package com.milktea.planet.service;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

class DrinkCacheEvictorTest {

    private final StringRedisTemplate redis = mock(StringRedisTemplate.class);
    private final DrinkCacheEvictor evictor = new DrinkCacheEvictor(redis);

    @AfterEach
    void cleanTransactionState() {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.clearSynchronization();
        }
        TransactionSynchronizationManager.setActualTransactionActive(false);
    }

    @Test
    void evictsImmediatelyWithoutTransaction() {
        evictor.evict(7L);

        verify(redis).delete(Set.of("milktea:drink:7"));
    }

    @Test
    void evictsOnlyAfterCommitWhenTransactionActive() {
        TransactionSynchronizationManager.setActualTransactionActive(true);
        TransactionSynchronizationManager.initSynchronization();

        evictor.evict(7L);

        verify(redis, never()).delete(anyCollection());
        List<TransactionSynchronization> syncs = TransactionSynchronizationManager.getSynchronizations();
        assertEquals(1, syncs.size());

        syncs.forEach(TransactionSynchronization::afterCommit);

        verify(redis).delete(Set.of("milktea:drink:7"));
    }

    @Test
    void rollbackDoesNotEvictCache() {
        TransactionSynchronizationManager.setActualTransactionActive(true);
        TransactionSynchronizationManager.initSynchronization();

        evictor.evict(7L);
        List<TransactionSynchronization> syncs = TransactionSynchronizationManager.getSynchronizations();
        syncs.forEach(s -> s.afterCompletion(TransactionSynchronization.STATUS_ROLLED_BACK));

        verify(redis, never()).delete(anyCollection());
    }

    @Test
    void evictAllDeduplicatesAndSkipsInvalidIds() {
        evictor.evictAll(Arrays.asList(7L, 7L, 8L, -1L, null));

        verify(redis).delete(new LinkedHashSet<>(List.of("milktea:drink:7", "milktea:drink:8")));
    }

    @Test
    void redisFailureDoesNotBreakBusinessFlow() {
        doThrow(new RuntimeException("redis down")).when(redis).delete(anyCollection());

        assertDoesNotThrow(() -> evictor.evict(7L));
    }
}
