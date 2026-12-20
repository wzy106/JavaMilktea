package com.milktea.planet.security;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class JwtAuthenticationFilterTest {

    private final JwtUtils jwtUtils = new JwtUtils(
            "milktea-planet-test-secret-key-0123456789-abcdef", 5);

    @AfterEach
    void tearDown() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void validTokenSetsAuthenticationWithMemberIdAndRole() throws Exception {
        TokenBlacklistService blacklist = mock(TokenBlacklistService.class);
        when(blacklist.isBlacklisted(org.mockito.ArgumentMatchers.anyString())).thenReturn(false);
        String token = jwtUtils.generateToken(42L, "MEMBER");
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/orders/my");
        request.addHeader("Authorization", "Bearer " + token);
        AtomicReference<Authentication> captured = new AtomicReference<>();

        new JwtAuthenticationFilter(jwtUtils, blacklist).doFilter(request,
                new MockHttpServletResponse(), (req, res) -> captured.set(
                        SecurityContextHolder.getContext().getAuthentication()));

        assertNotNull(captured.get());
        assertEquals(42L, captured.get().getPrincipal());
        assertEquals("ROLE_MEMBER", captured.get().getAuthorities().iterator().next().getAuthority());
    }

    @Test
    void blacklistedJtiIsRejected() throws Exception {
        TokenBlacklistService blacklist = mock(TokenBlacklistService.class);
        when(blacklist.isBlacklisted(org.mockito.ArgumentMatchers.anyString())).thenReturn(true);
        String token = jwtUtils.generateToken(42L, "MEMBER");
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/orders/my");
        request.addHeader("Authorization", "Bearer " + token);
        AtomicReference<Authentication> captured = new AtomicReference<>();

        new JwtAuthenticationFilter(jwtUtils, blacklist).doFilter(request,
                new MockHttpServletResponse(), (req, res) -> captured.set(
                        SecurityContextHolder.getContext().getAuthentication()));

        assertNull(captured.get());
    }

    @Test
    void missingTokenLeavesContextEmptyAndContinuesChain() throws Exception {
        TokenBlacklistService blacklist = mock(TokenBlacklistService.class);
        AtomicReference<Authentication> captured = new AtomicReference<>();

        new JwtAuthenticationFilter(jwtUtils, blacklist).doFilter(
                new MockHttpServletRequest("GET", "/api/drinks"),
                new MockHttpServletResponse(),
                (req, res) -> captured.set(SecurityContextHolder.getContext().getAuthentication()));

        assertNull(captured.get());
    }
}
