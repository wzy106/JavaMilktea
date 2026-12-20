package com.milktea.planet.security;

import io.jsonwebtoken.Claims;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;

/**
 * JWT 登出黑名单（第 18/20 课）：key = milktea:jwt:blacklist:{jti}，TTL = Token 剩余有效期。
 * Redis 不可用时 fail-open（只记日志，不阻断登录态校验）。
 */
@Service
public class TokenBlacklistService {

    private static final Logger log = LoggerFactory.getLogger(TokenBlacklistService.class);
    private static final String KEY_PREFIX = "milktea:jwt:blacklist:";

    private final StringRedisTemplate redis;

    public TokenBlacklistService(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public void blacklist(String jti, long ttlMillis) {
        if (jti == null || jti.isBlank() || ttlMillis <= 0) {
            return;
        }
        try {
            redis.opsForValue().set(KEY_PREFIX + jti, "1", Duration.ofMillis(ttlMillis));
        } catch (Exception e) {
            log.warn("写入 JWT 黑名单失败（Redis 不可用，跳过吊销）：{}", e.getMessage());
        }
    }

    public void blacklistToken(Claims claims) {
        if (claims == null) {
            return;
        }
        long remaining = Math.max(0, claims.getExpiration().getTime() - System.currentTimeMillis());
        blacklist(claims.getId(), remaining);
    }

    public boolean isBlacklisted(String jti) {
        if (jti == null || jti.isBlank()) {
            return false;
        }
        try {
            return Boolean.TRUE.equals(redis.hasKey(KEY_PREFIX + jti));
        } catch (Exception e) {
            log.warn("查询 JWT 黑名单失败（Redis 不可用，放行）：{}", e.getMessage());
            return false;
        }
    }
}
