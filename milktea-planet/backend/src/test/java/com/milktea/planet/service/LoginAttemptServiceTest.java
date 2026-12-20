package com.milktea.planet.service;

import com.milktea.planet.exception.BusinessException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class LoginAttemptServiceTest {

    private StringRedisTemplate redis;
    private ValueOperations<String, String> valueOps;
    private LoginAttemptService service;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redis = mock(StringRedisTemplate.class);
        valueOps = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(valueOps);
        service = new LoginAttemptService(redis);
    }

    @Test
    void locksAccountAfterMaxFailures() {
        String key = "milktea:auth:login:fail:13800000001";
        when(valueOps.get(key)).thenReturn(String.valueOf(LoginAttemptService.MAX_FAILURES));

        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.checkNotLocked("13800000001"));
        assertEquals(429, ex.getCode());
    }

    @Test
    void allowsWhenBelowThreshold() {
        when(valueOps.get("milktea:auth:login:fail:13800000001")).thenReturn("2");

        assertDoesNotThrow(() -> service.checkNotLocked("13800000001"));
    }

    @Test
    void firstFailureSetsExpire() {
        String key = "milktea:auth:login:fail:13800000001";
        when(valueOps.increment(key)).thenReturn(1L);

        service.recordFailure("13800000001");

        verify(redis).expire(key, Duration.ofMinutes(15));
    }

    @Test
    void successResetsCounter() {
        service.reset("13800000001");

        verify(redis).delete("milktea:auth:login:fail:13800000001");
    }

    @Test
    void redisFailureIsFailOpen() {
        when(valueOps.get(anyString())).thenThrow(new RuntimeException("redis down"));
        when(valueOps.increment(anyString())).thenThrow(new RuntimeException("redis down"));

        assertDoesNotThrow(() -> service.checkNotLocked("13800000001"));
        assertDoesNotThrow(() -> service.recordFailure("13800000001"));
        assertDoesNotThrow(() -> service.reset("13800000001"));
    }
}
