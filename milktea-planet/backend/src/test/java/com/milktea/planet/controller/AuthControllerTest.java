package com.milktea.planet.controller;

import com.milktea.planet.common.Result;
import com.milktea.planet.security.JwtUtils;
import com.milktea.planet.security.TokenBlacklistService;
import com.milktea.planet.service.AuthService;
import io.jsonwebtoken.Claims;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

class AuthControllerTest {

    private final AuthService authService = mock(AuthService.class);
    private final TokenBlacklistService blacklistService = mock(TokenBlacklistService.class);
    private final JwtUtils jwtUtils = new JwtUtils(
            "milktea-planet-test-secret-key-0123456789-abcdef", 5);
    private final AuthController controller = new AuthController(authService, jwtUtils, blacklistService);

    @Test
    void logoutBlacklistsCurrentTokenJti() {
        String token = jwtUtils.generateToken(9L, "MEMBER");

        Result<Void> result = controller.logout("Bearer " + token);

        assertEquals(200, result.getCode());
        ArgumentCaptor<Claims> captor = ArgumentCaptor.forClass(Claims.class);
        verify(blacklistService).blacklistToken(captor.capture());
        assertEquals("9", captor.getValue().getSubject());
    }

    @Test
    void logoutWithoutTokenIsIdempotent() {
        Result<Void> result = controller.logout(null);

        assertEquals(200, result.getCode());
        verify(blacklistService, never()).blacklistToken(any());
    }

    @Test
    void logoutWithInvalidTokenStillSucceeds() {
        Result<Void> result = controller.logout("Bearer not-a-jwt");

        assertEquals(200, result.getCode());
        verify(blacklistService, never()).blacklistToken(any());
    }
}
