package com.milktea.planet.service;

import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.exception.BusinessException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;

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

    /**
     * 原子 INCR + 条件 EXPIRE：首次失败设置 15 分钟 TTL，达到/超过阈值时每次失败重置 15 分钟 TTL，
     * 避免并发下 INCR 成功但 EXPIRE 失败导致 key 永不过期，以及锁定时间不从第 5 次失败重新计算。
     * ARGV[1] = 失败阈值，ARGV[2] = 锁定时长（秒）。
     */
    static final String RECORD_FAILURE_SCRIPT_TEXT =
            "local c = redis.call('INCR', KEYS[1]); "
                    + "if c == 1 or c >= tonumber(ARGV[1]) then "
                    + "redis.call('EXPIRE', KEYS[1], ARGV[2]); "
                    + "end; "
                    + "return c";
    static final DefaultRedisScript<Long> RECORD_FAILURE_SCRIPT =
            new DefaultRedisScript<>(RECORD_FAILURE_SCRIPT_TEXT, Long.class);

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
            Long count = redis.execute(RECORD_FAILURE_SCRIPT,
                    List.of(key(phone)),
                    String.valueOf(MAX_FAILURES),
                    String.valueOf(LOCK_DURATION.toSeconds()));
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
