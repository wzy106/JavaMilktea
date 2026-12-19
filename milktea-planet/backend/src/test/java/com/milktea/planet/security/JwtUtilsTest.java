package com.milktea.planet.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class JwtUtilsTest {

    private final JwtUtils jwtUtils = new JwtUtils(
            "milktea-planet-test-secret-key-0123456789-abcdef", 5);

    @Test
    void generateAndParseToken() {
        String token = jwtUtils.generateToken(42L, "MEMBER");

        Claims claims = jwtUtils.parseToken(token);

        assertEquals("42", claims.getSubject());
        assertEquals("MEMBER", claims.get("role", String.class));
        assertNotNull(claims.getId());
        assertTrue(jwtUtils.getRemainingMillis(claims) > 0);
    }

    @Test
    void rejectsShortSecret() {
        assertThrows(IllegalArgumentException.class, () -> new JwtUtils("short-secret", 5));
    }

    @Test
    void rejectsTamperedToken() {
        String token = jwtUtils.generateToken(1L, "MEMBER");
        String[] parts = token.split("\\.");
        String signature = parts[2];
        String tamperedSignature = (signature.charAt(0) == 'A' ? 'B' : 'A') + signature.substring(1);
        String tampered = parts[0] + "." + parts[1] + "." + tamperedSignature;

        assertThrows(JwtException.class, () -> jwtUtils.parseToken(tampered));
    }
}
