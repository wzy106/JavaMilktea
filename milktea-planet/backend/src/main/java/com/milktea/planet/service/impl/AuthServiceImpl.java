package com.milktea.planet.service.impl;

import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.dto.LoginRequest;
import com.milktea.planet.dto.LoginResponse;
import com.milktea.planet.dto.RegisterRequest;
import com.milktea.planet.entity.Member;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.MemberMapper;
import com.milktea.planet.security.JwtUtils;
import com.milktea.planet.service.AuthService;
import com.milktea.planet.service.LoginAttemptService;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class AuthServiceImpl implements AuthService {

    private final MemberMapper memberMapper;
    private final PasswordEncoder passwordEncoder;
    private final JwtUtils jwtUtils;
    private final LoginAttemptService loginAttemptService;

    public AuthServiceImpl(MemberMapper memberMapper, PasswordEncoder passwordEncoder, JwtUtils jwtUtils,
                           LoginAttemptService loginAttemptService) {
        this.memberMapper = memberMapper;
        this.passwordEncoder = passwordEncoder;
        this.jwtUtils = jwtUtils;
        this.loginAttemptService = loginAttemptService;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Long register(RegisterRequest request) {
        if (memberMapper.countByPhone(request.phone()) > 0) {
            throw new BusinessException(ErrorCode.CONFLICT, "手机号已注册，请直接登录");
        }
        Member member = new Member();
        member.setPhone(request.phone());
        member.setName(request.name().trim());
        member.setPasswordHash(passwordEncoder.encode(request.password()));
        member.setRole("MEMBER");
        memberMapper.insert(member);
        return member.getId();
    }

    @Override
    public LoginResponse login(LoginRequest request) {
        String phone = request.phone();
        loginAttemptService.checkNotLocked(phone);
        Member member = memberMapper.selectByPhone(phone);
        if (member == null || !passwordEncoder.matches(request.password(), member.getPasswordHash())) {
            loginAttemptService.recordFailure(phone);
            throw new BusinessException(ErrorCode.UNAUTHORIZED, "手机号或密码错误");
        }
        loginAttemptService.reset(phone);
        String token = jwtUtils.generateToken(member.getId(), member.getRole());
        return new LoginResponse(token, member.getId(), member.getName(), member.getRole());
    }
}
