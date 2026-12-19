package com.milktea.planet.service;

import com.milktea.planet.dto.LoginRequest;
import com.milktea.planet.dto.LoginResponse;
import com.milktea.planet.dto.RegisterRequest;

public interface AuthService {

    Long register(RegisterRequest request);

    LoginResponse login(LoginRequest request);
}
