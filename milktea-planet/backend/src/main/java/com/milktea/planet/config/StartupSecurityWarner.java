package com.milktea.planet.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * 启动安全告警：本地一键启动保留了默认开发凭据（方便体验），
 * 若生产部署忘记覆盖，启动时打印显著 WARN，提醒通过环境变量/.env 替换。
 */
@Component
public class StartupSecurityWarner {

    private static final Logger log = LoggerFactory.getLogger(StartupSecurityWarner.class);

    private static final Set<String> DEFAULT_JWT_SECRETS = Set.of(
            "milktea-planet-demo-secret-key-change-me-in-production-2024!",
            "milktea-planet-docker-demo-secret-key-please-change-2024!"
    );

    private final String jwtSecret;
    private final String dbPassword;
    private final String redisPassword;
    private final String rabbitPassword;

    public StartupSecurityWarner(@Value("${jwt.secret:}") String jwtSecret,
                                 @Value("${spring.datasource.password:}") String dbPassword,
                                 @Value("${spring.data.redis.password:}") String redisPassword,
                                 @Value("${spring.rabbitmq.password:}") String rabbitPassword) {
        this.jwtSecret = jwtSecret;
        this.dbPassword = dbPassword;
        this.redisPassword = redisPassword;
        this.rabbitPassword = rabbitPassword;
    }

    @EventListener(ApplicationReadyEvent.class)
    public void warnOnInsecureDefaults() {
        for (String warning : findWarnings(jwtSecret, dbPassword, redisPassword, rabbitPassword)) {
            log.warn("【安全告警】{}", warning);
        }
    }

    /** 返回不安全的默认配置告警列表（纯函数，便于单测）。 */
    static List<String> findWarnings(String jwtSecret, String dbPassword,
                                     String redisPassword, String rabbitPassword) {
        List<String> warnings = new ArrayList<>();
        if (jwtSecret == null || jwtSecret.isBlank() || DEFAULT_JWT_SECRETS.contains(jwtSecret)) {
            warnings.add("JWT_SECRET 使用了默认值，请通过环境变量/JWT_SECRET 设置至少 32 字节的强随机密钥");
        }
        if ("123456".equals(dbPassword) || (dbPassword != null && dbPassword.isBlank())) {
            warnings.add("数据库密码使用了默认/空值，请通过 SPRING_DATASOURCE_PASSWORD 设置强密码");
        }
        if (redisPassword == null || redisPassword.isBlank()) {
            warnings.add("Redis 未配置密码，请设置 SPRING_DATA_REDIS_PASSWORD 并启用 requirepass");
        }
        if ("admin123".equals(rabbitPassword) || (rabbitPassword != null && rabbitPassword.isBlank())) {
            warnings.add("RabbitMQ 使用了默认/空密码，请设置 SPRING_RABBITMQ_PASSWORD");
        }
        return warnings;
    }
}
