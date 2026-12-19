package com.milktea.planet.controller;

import com.milktea.planet.common.Result;
import com.milktea.planet.dto.LoginRequest;
import com.milktea.planet.dto.LoginResponse;
import com.milktea.planet.dto.RegisterRequest;
import com.milktea.planet.service.AuthService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/register")
    public Result<Long> register(@Valid @RequestBody RegisterRequest request) {
        return Result.success(authService.register(request));
    }

    @PostMapping("/login")
    public Result<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        return Result.success(authService.login(request));
    }

    @PostMapping("/logout")
    public Result<Void> logout() {
        // 无状态 JWT：生产可扩展为把 jti 写入 Redis 黑名单（见笔记第 20 课）
        return Result.success();
    }
}
