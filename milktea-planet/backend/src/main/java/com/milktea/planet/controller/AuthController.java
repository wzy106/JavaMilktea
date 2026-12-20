package com.milktea.planet.controller;

import com.milktea.planet.common.Result;
import com.milktea.planet.dto.LoginRequest;
import com.milktea.planet.dto.LoginResponse;
import com.milktea.planet.dto.RegisterRequest;
import com.milktea.planet.security.JwtUtils;
import com.milktea.planet.security.TokenBlacklistService;
import com.milktea.planet.service.AuthService;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private static final Logger log = LoggerFactory.getLogger(AuthController.class);
    private static final String BEARER_PREFIX = "Bearer ";

    private final AuthService authService;
    private final JwtUtils jwtUtils;
    private final TokenBlacklistService blacklistService;

    public AuthController(AuthService authService,
                          JwtUtils jwtUtils,
                          TokenBlacklistService blacklistService) {
        this.authService = authService;
        this.jwtUtils = jwtUtils;
        this.blacklistService = blacklistService;
    }

    @PostMapping("/register")
    public Result<Long> register(@Valid @RequestBody RegisterRequest request) {
        return Result.success(authService.register(request));
    }

    @PostMapping("/login")
    public Result<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        return Result.success(authService.login(request));
    }

    /** 登出：把当前 Token 的 jti 写入 Redis 黑名单（TTL = 剩余有效期），幂等且不依赖登录态 */
    @PostMapping("/logout")
    public Result<Void> logout(@RequestHeader(value = HttpHeaders.AUTHORIZATION, required = false) String authorization) {
        if (authorization != null && authorization.startsWith(BEARER_PREFIX)) {
            String token = authorization.substring(BEARER_PREFIX.length()).trim();
            try {
                Claims claims = jwtUtils.parseToken(token);
                blacklistService.blacklistToken(claims);
            } catch (JwtException | IllegalArgumentException e) {
                log.debug("登出时 Token 无效（忽略）：{}", e.getMessage());
            }
        }
        return Result.success();
    }
}
