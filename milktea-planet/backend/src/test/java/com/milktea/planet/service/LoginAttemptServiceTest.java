package com.milktea.planet.service;

import com.milktea.planet.exception.BusinessException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.data.redis.core.script.RedisScript;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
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
    void firstFailureExecutesAtomicLuaScriptWithTtl() {
        String key = "milktea:auth:login:fail:13800000001";
        doReturn(1L).when(redis).execute(any(RedisScript.class), anyList(), anyString(), anyString());

        service.recordFailure("13800000001");

        ArgumentCaptor<RedisScript<Long>> scriptCaptor = ArgumentCaptor.forClass(RedisScript.class);
        verify(redis).execute(scriptCaptor.capture(), eq(List.of(key)), eq("5"), eq("900"));
        RedisScript<Long> script = scriptCaptor.getValue();
        assertEquals(Long.class, script.getResultType());
        String lua = script.getScriptAsString();
        assertEquals(LoginAttemptService.RECORD_FAILURE_SCRIPT_TEXT, lua);
        assertTrue(lua.contains("INCR"));
        assertTrue(lua.contains("c == 1"));
        assertTrue(lua.contains("EXPIRE"));
    }

    @Test
    void reachingThresholdExecutesScriptThatResetsTtlOnEveryFailure() {
        String key = "milktea:auth:login:fail:13800000001";
        doReturn(5L).when(redis).execute(any(RedisScript.class), anyList(), anyString(), anyString());

        service.recordFailure("13800000001");

        ArgumentCaptor<RedisScript<Long>> scriptCaptor = ArgumentCaptor.forClass(RedisScript.class);
        verify(redis).execute(scriptCaptor.capture(), eq(List.of(key)), eq("5"), eq("900"));
        String lua = scriptCaptor.getValue().getScriptAsString();
        // 达到/超过阈值时（c >= ARGV[1]）同样执行 EXPIRE，从第 5 次失败重新计算 15 分钟锁定
        assertTrue(lua.contains("c >= tonumber(ARGV[1])"));
        assertTrue(lua.contains("redis.call('EXPIRE', KEYS[1], ARGV[2])"));
        // 阈值与锁定时长通过参数传入：5 次失败、900 秒（15 分钟）
        verify(redis).execute(any(RedisScript.class), eq(List.of(key)), eq("5"), eq("900"));
    }

    @Test
    void successResetsCounter() {
        service.reset("13800000001");

        verify(redis).delete("milktea:auth:login:fail:13800000001");
    }

    @Test
    void redisFailureIsFailOpen() {
        when(valueOps.get(anyString())).thenThrow(new RuntimeException("redis down"));
        doThrow(new RuntimeException("redis down"))
                .when(redis).execute(any(RedisScript.class), anyList(), anyString(), anyString());
        when(redis.delete(anyString())).thenThrow(new RuntimeException("redis down"));

        assertDoesNotThrow(() -> service.checkNotLocked("13800000001"));
        assertDoesNotThrow(() -> service.recordFailure("13800000001"));
        assertDoesNotThrow(() -> service.reset("13800000001"));
    }
}
