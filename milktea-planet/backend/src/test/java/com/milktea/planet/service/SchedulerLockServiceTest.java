package com.milktea.planet.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.data.redis.core.script.RedisScript;

import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SchedulerLockServiceTest {

    private StringRedisTemplate redis;
    private ValueOperations<String, String> valueOps;
    private SchedulerLockService service;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redis = mock(StringRedisTemplate.class);
        valueOps = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(valueOps);
        service = new SchedulerLockService(redis);
    }

    @Test
    void tryLockUsesSetIfAbsentWithTtl() {
        when(valueOps.setIfAbsent(eq("milktea:lock:test"), anyString(), eq(Duration.ofSeconds(30))))
                .thenReturn(true);

        assertTrue(service.tryLock("milktea:lock:test", Duration.ofSeconds(30)));
        verify(valueOps).setIfAbsent(eq("milktea:lock:test"), anyString(), eq(Duration.ofSeconds(30)));
    }

    @Test
    void executeWithLockRunsAndReleasesWhenAcquired() {
        when(valueOps.setIfAbsent(anyString(), anyString(), any(Duration.class))).thenReturn(true);
        AtomicInteger calls = new AtomicInteger();

        Optional<Integer> result = service.executeWithLock("milktea:lock:test", Duration.ofSeconds(10), () -> {
            calls.incrementAndGet();
            return 42;
        });

        assertEquals(Optional.of(42), result);
        assertEquals(1, calls.get());
        verify(redis).execute(any(RedisScript.class), eq(List.of("milktea:lock:test")), anyString());
    }

    @Test
    void executeWithLockSkipsWhenLockHeldByOtherInstance() {
        when(valueOps.setIfAbsent(anyString(), anyString(), any(Duration.class))).thenReturn(false);
        AtomicInteger calls = new AtomicInteger();

        Optional<Integer> result = service.executeWithLock("milktea:lock:test", Duration.ofSeconds(10), () -> {
            calls.incrementAndGet();
            return 1;
        });

        assertFalse(result.isPresent());
        assertEquals(0, calls.get());
        verify(redis, never()).execute(any(RedisScript.class), anyList(), anyString());
    }

    @Test
    void redisFailureFailsOpenAndStillRunsAction() {
        when(valueOps.setIfAbsent(anyString(), anyString(), any(Duration.class)))
                .thenThrow(new RuntimeException("redis down"));
        when(redis.execute(any(RedisScript.class), anyList(), anyString()))
                .thenThrow(new RuntimeException("redis down"));

        Optional<String> result = service.executeWithLock("milktea:lock:test", Duration.ofSeconds(10), () -> "ok");

        assertEquals(Optional.of("ok"), result);
    }

    @Test
    void actionExceptionStillReleasesLock() {
        when(valueOps.setIfAbsent(anyString(), anyString(), any(Duration.class))).thenReturn(true);

        assertThrows(IllegalStateException.class, () -> service.executeWithLock(
                "milktea:lock:test", Duration.ofSeconds(10), () -> {
                    throw new IllegalStateException("boom");
                }));

        verify(redis).execute(any(RedisScript.class), eq(List.of("milktea:lock:test")), anyString());
    }
}
