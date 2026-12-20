package com.milktea.planet.service;

import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.exception.BusinessException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;

/**
 * 登录失败限流/锁定：同一手机号连续失败 5 次后锁定 15 分钟（Redis 计数）。
 * Redis 不可用时 fail-open，不影响正常登录。
 */
@Service
public class LoginAttemptService {

    private static final Logger log = LoggerFactory.getLogger(LoginAttemptService.class);
    public static final int MAX_FAILURES = 5;
    private static final Duration LOCK_DURATION = Duration.ofMinutes(15);
    private static final String KEY_PREFIX = "milktea:auth:login:fail:";

    private final StringRedisTemplate redis;

    public LoginAttemptService(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public void checkNotLocked(String phone) {
        try {
            String raw = redis.opsForValue().get(key(phone));
            if (raw != null && parseInt(raw) >= MAX_FAILURES) {
                throw new BusinessException(ErrorCode.TOO_MANY_REQUESTS, "登录失败次数过多，请 15 分钟后再试");
            }
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            log.warn("读取登录失败次数失败（跳过锁定检查）：{}", e.getMessage());
        }
    }

    public void recordFailure(String phone) {
        try {
            String key = key(phone);
            Long count = redis.opsForValue().increment(key);
            if (count != null && count == 1L) {
                redis.expire(key, LOCK_DURATION);
            }
            if (count != null && count >= MAX_FAILURES) {
                log.warn("手机号 {} 登录失败已达 {} 次，锁定 {} 分钟", phone, count, LOCK_DURATION.toMinutes());
            }
        } catch (Exception e) {
            log.warn("记录登录失败次数失败：{}", e.getMessage());
        }
    }

    public void reset(String phone) {
        try {
            redis.delete(key(phone));
        } catch (Exception e) {
            log.warn("清除登录失败次数失败：{}", e.getMessage());
        }
    }

    private String key(String phone) {
        return KEY_PREFIX + phone;
    }

    private int parseInt(String raw) {
        try {
            return Integer.parseInt(raw);
        } catch (NumberFormatException e) {
            return 0;
        }
    }
}
