package com.milktea.planet.controller;

import com.milktea.planet.client.AiServiceClient;
import com.milktea.planet.common.Result;
import com.milktea.planet.dto.AiRecommendRequest;
import com.milktea.planet.dto.AiRecommendResponse;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/ai")
public class AiController {

    private final AiServiceClient aiServiceClient;

    public AiController(AiServiceClient aiServiceClient) {
        this.aiServiceClient = aiServiceClient;
    }

    @PostMapping("/recommend")
    public Result<AiRecommendResponse> recommend(@Valid @RequestBody AiRecommendRequest request,
                                                 @AuthenticationPrincipal Long memberId) {
        AiRecommendResponse resp = aiServiceClient.recommend(request, memberId);
        return Result.success(resp != null ? resp : AiRecommendResponse.fallback());
    }
}
