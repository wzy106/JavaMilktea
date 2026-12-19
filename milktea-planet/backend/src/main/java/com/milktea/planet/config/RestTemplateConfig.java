package com.milktea.planet.config;

import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.client.RestTemplate;

import java.time.Duration;

@Configuration
public class RestTemplateConfig {

    @Bean
    public RestTemplate restTemplate(RestTemplateBuilder builder) {
        return builder
                .setConnectTimeout(Duration.ofSeconds(2))
                // 需 >= Python 侧 LLM_TIMEOUT_SECONDS + 余量（第 27 课：默认 LLM 超时 30s）
                .setReadTimeout(Duration.ofSeconds(35))
                .build();
    }
}
