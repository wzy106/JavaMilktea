package com.milktea.planet.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.security.JwtUtils;
import com.milktea.planet.security.TokenBlacklistService;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validation;
import jakarta.validation.Validator;
import jakarta.validation.ValidatorFactory;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;

class SecurityHardeningTest {

    @Test
    void bcryptCostIsTwelve() {
        SecurityConfig config = new SecurityConfig(
                new JwtUtils("milktea-planet-test-secret-key-0123456789-abcdef", 5),
                mock(TokenBlacklistService.class), new ObjectMapper());
        PasswordEncoder encoder = config.passwordEncoder();
        String hash = encoder.encode("StrongPass123");
        assertTrue(hash.startsWith("$2a$12$"), "新密码哈希应使用 BCrypt cost=12，实际：" + hash);
        assertTrue(encoder.matches("StrongPass123", hash));
        // 历史 cost=10 的种子密码哈希仍应能校验通过（示例：123456）
        assertTrue(encoder.matches("123456",
                "$2a$10$iMPxUPd/AdE3r9N2vZuKsOJuFzZurs.MyfZvcwFVFZxh1Xj/vsEXO"));
    }

    @Test
    void registerRejectsShortPassword() {
        try (ValidatorFactory factory = Validation.buildDefaultValidatorFactory()) {
            Validator validator = factory.getValidator();
            var req = new com.milktea.planet.dto.RegisterRequest("13800000009", "测试用户", "1234567");
            Set<ConstraintViolation<com.milktea.planet.dto.RegisterRequest>> violations = validator.validate(req);
            assertFalse(violations.isEmpty(), "7 位密码应校验失败");

            var ok = new com.milktea.planet.dto.RegisterRequest("13800000009", "测试用户", "12345678");
            assertTrue(validator.validate(ok).isEmpty(), "8 位密码应校验通过");
        }
    }

    @Test
    void startupWarningsDetectDefaultsAndInsecureValues() {
        List<String> warnings = StartupSecurityWarner.findWarnings(
                "milktea-planet-docker-demo-secret-key-please-change-2024!",
                "123456", "", "admin123");
        assertEquals(4, warnings.size());

        List<String> safe = StartupSecurityWarner.findWarnings(
                "a-very-long-and-random-production-jwt-secret-key-2026",
                "S3cureDbPass!", "redis-secret", "rabbit-secret");
        assertTrue(safe.isEmpty());
    }
}
