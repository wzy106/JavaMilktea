package com.milktea.planet.client;

import com.milktea.planet.dto.AiChatResponse;
import com.milktea.planet.dto.AiRecommendRequest;
import com.milktea.planet.dto.AiRecommendResponse;
import com.milktea.planet.properties.AiServiceProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestTemplate;

import java.util.LinkedHashMap;
import java.util.Map;

@Component
public class AiServiceClient {

    private static final Logger log = LoggerFactory.getLogger(AiServiceClient.class);

    private final RestTemplate restTemplate;
    private final AiServiceProperties properties;

    public AiServiceClient(RestTemplate restTemplate, AiServiceProperties properties) {
        this.restTemplate = restTemplate;
        this.properties = properties;
    }

    /** 调用 Python AI 推荐接口；失败返回 null，由上层展示降级推荐 */
    public AiRecommendResponse recommend(AiRecommendRequest req, Long memberId) {
        String url = properties.getBaseUrl() + "/api/ai/recommend";
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("mood", (req.mood() == null || req.mood().isBlank()) ? "开心" : req.mood());
        body.put("preference", req.preference());
        if (req.maxPriceCents() != null) {
            body.put("max_price_cents", req.maxPriceCents());
        }
        body.put("member_id", memberId);

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        HttpEntity<Map<String, Object>> entity = new HttpEntity<>(body, headers);

        long start = System.currentTimeMillis();
        try {
            ResponseEntity<AiRecommendResponse> response =
                    restTemplate.exchange(url, HttpMethod.POST, entity, AiRecommendResponse.class);
            log.info("AI 推荐调用成功：memberId={}, 耗时={}ms", memberId, System.currentTimeMillis() - start);
            return response.getBody();
        } catch (ResourceAccessException e) {
            log.warn("AI 服务不可达或超时（{}ms）：{}", System.currentTimeMillis() - start, e.getMessage());
            return null;
        } catch (HttpStatusCodeException e) {
            log.warn("AI 服务返回错误 {}：{}", e.getStatusCode(), e.getResponseBodyAsString());
            return null;
        } catch (Exception e) {
            log.error("调用 AI 服务出现未知异常", e);
            return null;
        }
    }

    /** 调用 Python RAG 客服（非流式）；失败返回降级提示 */
    public AiChatResponse chat(Long memberId, String question) {
        String url = properties.getBaseUrl() + "/api/rag/chat";
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("question", question);
        body.put("user_id", memberId);

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        HttpEntity<Map<String, Object>> entity = new HttpEntity<>(body, headers);

        long start = System.currentTimeMillis();
        try {
            ResponseEntity<AiChatResponse> response =
                    restTemplate.exchange(url, HttpMethod.POST, entity, AiChatResponse.class);
            AiChatResponse resp = response.getBody();
            log.info("RAG 客服调用成功：memberId={}, 耗时={}ms, hit={}",
                    memberId, System.currentTimeMillis() - start, resp != null && resp.hit());
            return resp != null ? resp
                    : AiChatResponse.fallback("智能客服暂时开小差了，请稍后再试，或联系人工客服：400-000-1234。");
        } catch (ResourceAccessException e) {
            log.warn("AI 客服不可达/超时：{}", e.getMessage());
        } catch (HttpStatusCodeException e) {
            log.error("AI 客服返回错误 {}：{}", e.getStatusCode(), e.getResponseBodyAsString());
        } catch (Exception e) {
            log.error("调用 AI 客服异常", e);
        }
        return AiChatResponse.fallback("智能客服暂时开小差了，请稍后再试，或联系人工客服：400-000-1234。");
    }
}
