package com.milktea.planet.security;

import io.jsonwebtoken.Claims;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class TokenBlacklistServiceTest {

    private StringRedisTemplate redis;
    private ValueOperations<String, String> valueOps;
    private TokenBlacklistService service;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redis = mock(StringRedisTemplate.class);
        valueOps = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(valueOps);
        service = new TokenBlacklistService(redis);
    }

    @Test
    void blacklistWritesKeyWithRemainingTtl() {
        service.blacklist("jti-1", 60_000L);

        verify(valueOps).set("milktea:jwt:blacklist:jti-1", "1", Duration.ofMillis(60_000L));
    }

    @Test
    void blacklistTokenUsesClaimsJtiAndRemainingMillis() {
        JwtUtils jwtUtils = new JwtUtils(
                "milktea-planet-test-secret-key-0123456789-abcdef", 2);
        Claims claims = jwtUtils.parseToken(jwtUtils.generateToken(1L, "MEMBER"));
        String jti = claims.getId();

        service.blacklistToken(claims);

        ArgumentCaptor<Duration> ttl = ArgumentCaptor.forClass(Duration.class);
        verify(valueOps).set(eq("milktea:jwt:blacklist:" + jti), eq("1"), ttl.capture());
        assertTrue(ttl.getValue().toMillis() > 0 && ttl.getValue().toMillis() <= 120_000L);
    }

    @Test
    void isBlacklistedReturnsTrueWhenKeyExists() {
        when(redis.hasKey("milktea:jwt:blacklist:jti-1")).thenReturn(true);

        assertTrue(service.isBlacklisted("jti-1"));
        assertFalse(service.isBlacklisted("jti-unknown"));
        assertFalse(service.isBlacklisted(null));
    }

    @Test
    void redisFailureFailsOpen() {
        when(redis.hasKey(anyString())).thenThrow(new RuntimeException("redis down"));

        assertFalse(service.isBlacklisted("jti-1"));
        // 写入失败也不应抛出，避免登出接口 500
        service.blacklist("jti-1", 1_000L);
    }
}
