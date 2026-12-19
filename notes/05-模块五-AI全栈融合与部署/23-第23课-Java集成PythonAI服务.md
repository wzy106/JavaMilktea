# 第 23 课：Java 集成 Python AI 服务

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[🧪 工程化加餐：单元测试与接口测试（JUnit 5 + Mockito + MockMvc）](../04-模块四-SpringBoot企业级开发/加餐-单元测试与接口测试.md) · ➡️ 下一课：[第 24 课：Docker 打包与 Docker Compose 一键部署](24-第24课-Docker与Compose部署.md)

> 🎬 **项目进度**：产品提出"根据用户心情和口味偏好推荐饮品"。大模型生态、向量库、Prompt 编排都在 Python，而订单、会员、鉴权、并发在 Java。强扭的瓜不甜 —— 让两边各干各的，用 HTTP JSON 握手：Java 做**业务网关**，Python 做**AI 服务**。
>
> 🎯 **本课目标**：理解 Java + Python 职责分工；用 FastAPI 写带 Pydantic 校验的 AI 推荐服务；用 `RestTemplate` 从 Spring Boot 调用它（超时、DTO、异常处理、降级）；理解跨语言 JSON 字段命名/状态码/编码坑；了解 WebClient/RestClient/Spring AI/gRPC 等替代方案。

## 1. 架构分工：让合适的语言干合适的事

```text
┌───────────────────────────── 用户 / 前端 ─────────────────────────────┐
│                 POST /api/ai/recommend  (JWT Bearer)                   │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   ▼
┌────────────────────── Java 网关（Spring Boot :8080）────────────────────┐
│  JWT 鉴权 → 参数校验 → 限流（Redis）→ 业务分支 → 记录调用日志/审计        │
│  RestTemplate（超时 3s/10s）── HTTP JSON ──▶  Python AI 服务            │
│        ▲ 失败：Circuit Breaker / 降级：返回热销榜规则推荐（degraded=true）│
└────────┼───────────────────────────────────────────────────────────────┘
         │  HTTP/1.1  POST /api/ai/recommend
         │  Content-Type: application/json; charset=utf-8
         ▼
┌──────────────────── Python AI 服务（FastAPI :8000）─────────────────────┐
│  请求校验（Pydantic）→ Prompt 组装 / 规则与模型调用 → 返回 JSON          │
│  /health 健康检查；/api/ai/recommend；/api/rag/chat（第25课）            │
└─────────────────────────────────────────────────────────────────────────┘
```

**为什么这样分？**

| 角色 | 优势 | 负责 |
| :--- | :--- | :--- |
| **Java / Spring Boot** | 强类型、成熟的企业级生态、事务、并发、安全、监控完善 | 入口网关、鉴权、参数校验、限流、业务编排、订单/会员数据、Redis、MQ |
| **Python / FastAPI** | LLM SDK 生态最全、向量库/Embedding/Agent 框架多、迭代快 | 模型调用、Prompt 编排、Embedding/检索、RAG、Agent 工具 |

- 通信协议：**HTTP RESTful + JSON**（简单通用、跨语言、易调试）；性能/流式要求更高可考虑 gRPC 或 SSE/WebSocket（第 25 课提流式）。
- **服务边界原则**：Python 服务不直接连业务数据库写订单（避免双写破坏事务一致性）；需要业务数据时由 Java 传过去或提供内部 API。本项目的 Python AI 服务是**无状态、尽量纯函数**的。

## 2. Python 端：FastAPI AI 推荐服务

**依赖 `ai-service/requirements.txt`**：

```text
fastapi==0.115.0
uvicorn[standard]==0.30.6
pydantic==2.9.2
httpx==0.27.2
```

**`ai-service/ai_service.py`（先实现推荐接口；第 25 课会加入 RAG 接口）**：

```python
import os
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="MilkTea Planet AI Service", version="0.5.0")

# 模拟"菜单数据"：真实项目中可由 Java 传过来，或从共享配置/只读接口获取
MENU = [
    {"name": "波霸奶茶", "category": "奶茶", "price_cents": 1550, "tags": ["经典", "有嚼劲", "甜"]},
    {"name": "满杯柠檬茶", "category": "果茶", "price_cents": 1200, "tags": ["清爽", "酸甜", "解腻"]},
    {"name": "生椰拿铁", "category": "咖啡", "price_cents": 1800, "tags": ["提神", "香浓", "低糖"]},
    {"name": "芋泥波波奶绿", "category": "奶茶", "price_cents": 1700, "tags": ["饱腹", "甜", "经典"]},
]

# ---------- 请求/响应模型（Pydantic 自动做类型校验） ----------
class RecommendRequest(BaseModel):
    mood: str = Field(default="开心", description="当前心情：开心/疲惫/焦虑/想吃点甜的...")
    preference: str = Field(default="奶茶", description="偏好的品类：奶茶/果茶/咖啡")
    max_price_cents: Optional[int] = Field(default=None, ge=100, le=100000, description="能接受的最高单价（分）")
    member_id: Optional[int] = Field(default=None, description="会员 ID（由 Java 网关传入）")

class RecommendItem(BaseModel):
    name: str
    reason: str
    price_cents: int

class RecommendResponse(BaseModel):
    code: int = 200
    message: str = "success"
    degraded: bool = False
    recommendations: list[RecommendItem] = []

# ---------- 推荐逻辑（示例：规则/关键词匹配；真实项目替换为 LLM 调用） ----------
def recommend_by_rules(req: RecommendRequest) -> list[RecommendItem]:
    """根据偏好和心情做简单规则推荐；真实场景可把下面拼成 Prompt 调大模型。"""
    candidates = [d for d in MENU if d["category"] == req.preference] or MENU
    if req.max_price_cents is not None:
        candidates = [d for d in candidates if d["price_cents"] <= req.max_price_cents]

    mood_reason = {
        "疲惫": "提神醒脑，缓解疲惫",
        "焦虑": "甜甜的让你放松一下",
        "开心": "好心情配好喝的，绝配",
        "解腻": "清爽解腻",
    }
    reason = mood_reason.get(req.mood, f"符合你「{req.mood}」的心情")
    return [
        RecommendItem(name=d["name"], reason=f"{reason}（{','.join(d['tags'][:2])}）",
                      price_cents=d["price_cents"])
        for d in candidates[:3]
    ]

@app.get("/health")
def health():
    return {"status": "ok", "service": "milktea-ai"}

@app.post("/api/ai/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    try:
        items = recommend_by_rules(req)
        if not items:
            raise HTTPException(status_code=404, detail="没有符合条件（偏好/预算）的饮品")
        return RecommendResponse(recommendations=items)
    except HTTPException:
        raise
    except Exception as e:          # 未知异常不暴露堆栈细节
        print(f"[ERROR] recommend failed: {e}")
        raise HTTPException(status_code=500, detail="AI 推荐服务内部错误")
```

**启动与自测**：

```bash
cd ai-service
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn ai_service:app --host 0.0.0.0 --port 8000 --reload
```

```bash
# 健康检查
curl http://localhost:8000/health

# 推荐
curl -X POST http://localhost:8000/api/ai/recommend \
  -H "Content-Type: application/json" \
  -d '{"mood":"疲惫","preference":"咖啡","max_price_cents":2000,"member_id":1}'
# {"code":200,"message":"success","degraded":false,"recommendations":[{"name":"生椰拿铁","reason":"提神醒脑，缓解疲惫（提神,香浓）","price_cents":1800}]}

# 校验失败（FastAPI 自动返回 422）：max_price_cents 为负数
curl -i -X POST http://localhost:8000/api/ai/recommend \
  -H "Content-Type: application/json" -d '{"mood":"开心","preference":"奶茶","max_price_cents":-1}'
# HTTP/1.1 422 Unprocessable Entity
```

**FastAPI 要点**：

- **Pydantic**：请求体自动解析 JSON + 校验类型/范围，失败自动返回 **422 Unprocessable Entity**（不是 400！Java 侧处理错误时要区分）；
- **`def` vs `async def`**：FastAPI 中 `def` 端点会在线程池执行（可以放同步阻塞代码）；`async def` 端点运行在事件循环线程，里面**不能直接调用阻塞型 HTTP/DB 客户端**（会阻塞整个事件循环，要用 `httpx.AsyncClient` 等异步库）；
- **文档**：启动后访问 `http://localhost:8000/docs` 有自动生成的 Swagger UI，非常方便联调；
- **`--host 0.0.0.0`**：容器或跨机器访问必须监听所有网卡（127.0.0.1 只能本机访问）；
- **真实调 LLM 的写法（示例，OpenAI 兼容接口）**：

```python
# 可选：接入真实大模型（OpenAI 兼容协议的接口，如 DashScope/DeepSeek/vLLM/Ollama 的 OpenAI 兼容端点）
import httpx

async def call_llm(prompt: str) -> str:
    base_url = os.getenv("LLM_BASE_URL", "")            # 如 https://api.deepseek.com/v1
    api_key = os.getenv("LLM_API_KEY", "")
    model = os.getenv("LLM_MODEL", "deepseek-chat")
    if not base_url or not api_key:
        return "（未配置大模型，当前为模拟返回）"            # 本地演示降级
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "temperature": 0.3,
                  "messages": [{"role": "user", "content": prompt}]},
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
```

> API Key 只从环境变量读取，**永远不要写死在代码里或提交到 Git**。

## 3. Java 端：`RestTemplate` 调用 Python 服务

**配置 RestTemplate（设置连接/读取超时 —— 极其重要）**：

```java
package com.milktea.planet.config;

import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.client.RestTemplate;

import java.time.Duration;

@Configuration
public class RestTemplateConfig {

    /**
     * RestTemplate 默认使用 SimpleClientHttpRequestFactory，连接/读取超时是无限长！
     * 下游 Python 服务一旦卡死，Java 的 Tomcat 工作线程会被全部拖死 -> 必须设置超时。
     */
    @Bean
    public RestTemplate restTemplate(RestTemplateBuilder builder) {
        return builder
                .connectTimeout(Duration.ofSeconds(2))   // 建立 TCP 连接超时
                .readTimeout(Duration.ofSeconds(10))     // 等待响应超时（LLM 推理可能慢，按业务调）
                .build();
    }
}
```

**配置属性绑定**：

```yaml
ai:
  service:
    base-url: ${AI_SERVICE_BASE_URL:http://localhost:8000}
    read-timeout-seconds: 10
```

```java
package com.milktea.planet.properties;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "ai.service")
public class AiServiceProperties {
    private String baseUrl = "http://localhost:8000";
    private int readTimeoutSeconds = 10;
    // getter / setter
}
```

> 记得在启动类加 `@ConfigurationPropertiesScan` 或在该类上加 `@Component`，属性绑定才会生效。

**请求 / 响应 DTO**：

```java
package com.milktea.planet.dto;

import jakarta.validation.constraints.*;

public record AiRecommendRequest(
        @Size(max = 20, message = "心情描述最多 20 字")
        String mood,

        @NotBlank(message = "请选择偏好的品类")
        @Pattern(regexp = "奶茶|果茶|咖啡", message = "偏好只能是：奶茶/果茶/咖啡")
        String preference,

        @Min(value = 100, message = "预算最低 1 元")
        @Max(value = 100000, message = "预算上限 1000 元")
        Integer maxPriceCents
) {}
```

```java
package com.milktea.planet.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.ArrayList;
import java.util.List;

/** 下游 Python 服务的响应（字段名与 Python 侧完全一致，Python 用 snake_case） */
@JsonIgnoreProperties(ignoreUnknown = true)   // 下游新增字段时不会导致反序列化报错
public class AiRecommendResponse {
    private int code;
    private String message;
    private boolean degraded;
    private List<Recommendation> recommendations = new ArrayList<>();

    public static class Recommendation {
        private String name;
        private String reason;
        private long priceCents;      // Python 字段 price_cents -> Jackson 自动映射 priceCents（默认支持蛇形转驼峰？）
        // getter / setter ...
    }
    // getter / setter ...
}
```

> **字段命名对齐细节**：Spring Boot 默认的 Jackson `PropertyNamingStrategy` 是 `LOWER_CAMEL_CASE`，它**不会**自动把 `price_cents` 映射到 `priceCents`！两种解决办法：
> 1. 在字段上加 `@JsonProperty("price_cents")`；
> 2. 或在 `application.yml` 配 `spring.jackson.property-naming-strategy=SNAKE_CASE`（影响全局所有接口，需与前端约定）。
> 本课采用 `@JsonProperty("price_cents")` 精确控制，避免影响已有接口：

```java
public static class Recommendation {
    private String name;
    private String reason;

    @com.fasterxml.jackson.annotation.JsonProperty("price_cents")
    private long priceCents;

    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
    public String getReason() { return reason; }
    public void setReason(String reason) { this.reason = reason; }
    public long getPriceCents() { return priceCents; }
    public void setPriceCents(long priceCents) { this.priceCents = priceCents; }
}
```

**AI 客户端（含审计日志 + 异常分类处理 + 超时）**：

```java
package com.milktea.planet.client;

import com.milktea.planet.dto.AiRecommendRequest;
import com.milktea.planet.dto.AiRecommendResponse;
import com.milktea.planet.properties.AiServiceProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.*;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestTemplate;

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

    /**
     * 调用 Python AI 推荐接口。
     * 返回 null 表示降级（调用方自行提供兜底推荐）；调用 4xx 参数错误直接抛业务异常？——这里统一返回 null 由上层降级更稳。
     */
    public AiRecommendResponse recommend(AiRecommendRequest req, Long memberId) {
        String url = properties.getBaseUrl() + "/api/ai/recommend";

        // 组装请求体：字段名对齐 Python Pydantic（snake_case）
        Map<String, Object> body = new java.util.LinkedHashMap<>();
        body.put("mood", req.mood() == null || req.mood().isBlank() ? "开心" : req.mood());
        body.put("preference", req.preference());
        if (req.maxPriceCents() != null) body.put("max_price_cents", req.maxPriceCents());
        body.put("member_id", memberId);

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        // 服务间调用可以加内部鉴权头（网关和服务约定一个 INTERNAL_TOKEN）
        // headers.set("X-Internal-Token", internalToken);
        HttpEntity<Map<String, Object>> entity = new HttpEntity<>(body, headers);

        long start = System.currentTimeMillis();
        try {
            ResponseEntity<AiRecommendResponse> response = restTemplate.exchange(
                    url, HttpMethod.POST, entity, AiRecommendResponse.class);
            long cost = System.currentTimeMillis() - start;
            log.info("AI 推荐调用成功：memberId={}, preference={}, 耗时={}ms", memberId, req.preference(), cost);
            return response.getBody();
        } catch (ResourceAccessException e) {
            // 连接超时/拒绝连接/读超时（IOException 被包装）—— Python 服务挂了或太慢：降级
            log.warn("AI 服务不可达或超时（{}ms）：{}", System.currentTimeMillis() - start, e.getMessage());
            return null;
        } catch (HttpClientErrorException e) {
            // 4xx：我们的请求有问题（参数错、422 校验失败、404 无结果），重试无意义
            log.warn("AI 服务返回客户端错误 {}：{}", e.getStatusCode(), e.getResponseBodyAsString());
            return null;
        } catch (HttpServerErrorException e) {
            // 5xx：Python 服务内部错误，可以记录并考虑有限重试/熔断
            log.error("AI 服务内部错误 {}：{}", e.getStatusCode(), e.getResponseBodyAsString());
            return null;
        } catch (Exception e) {
            log.error("调用 AI 服务出现未知异常", e);
            return null;
        }
    }
}
```

**AI 业务层（降级兜底推荐）与 Controller**：

```java
@Service
public class AiRecommendServiceImpl implements AiRecommendService {

    private static final Logger log = LoggerFactory.getLogger(AiRecommendServiceImpl.class);

    private final AiServiceClient aiServiceClient;
    private final StringRedisTemplate redis;      // 可缓存热门推荐结果

    public AiRecommendServiceImpl(AiServiceClient aiServiceClient, StringRedisTemplate redis) {
        this.aiServiceClient = aiServiceClient;
        this.redis = redis;
    }

    @Override
    public AiRecommendResponse recommend(AiRecommendRequest req, Long memberId) {
        AiRecommendResponse aiResp = aiServiceClient.recommend(req, memberId);
        if (aiResp != null && aiResp.getRecommendations() != null && !aiResp.getRecommendations().isEmpty()) {
            return aiResp;
        }
        // 降级：AI 不可用时按静态规则给推荐，不阻塞用户点单
        log.info("AI 推荐不可用，启用规则降级：memberId={}", memberId);
        AiRecommendResponse fallback = new AiRecommendResponse();
        fallback.setCode(200);
        fallback.setMessage("AI 服务繁忙，已为你展示热销推荐");
        fallback.setDegraded(true);

        AiRecommendResponse.Recommendation hot = new AiRecommendResponse.Recommendation();
        hot.setName("波霸奶茶");
        hot.setReason("门店热销 TOP1，经典不出错");
        hot.setPriceCents(1550L);
        fallback.getRecommendations().add(hot);
        return fallback;
    }
}
```

```java
package com.milktea.planet.controller;

import com.milktea.planet.common.Result;
import com.milktea.planet.dto.AiRecommendRequest;
import com.milktea.planet.dto.AiRecommendResponse;
import com.milktea.planet.service.AiRecommendService;
import jakarta.validation.Valid;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/ai")
public class AiController {

    private final AiRecommendService aiRecommendService;

    public AiController(AiRecommendService aiRecommendService) {
        this.aiRecommendService = aiRecommendService;
    }

    @PostMapping("/recommend")
    public Result<AiRecommendResponse> recommend(@Valid @RequestBody AiRecommendRequest request,
                                                  @AuthenticationPrincipal Long memberId) {
        return Result.success(aiRecommendService.recommend(request, memberId));
    }
}
```

**测试**：

```bash
# 先启动 Python 服务 (:8000)，再启动 Java (:8080)，带登录 Token 调用：
curl -X POST http://localhost:8080/api/ai/recommend \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"mood":"疲惫","preference":"咖啡","maxPriceCents":2000}'
# 正常：{"code":200,"message":"success","data":{"code":200,"message":"success","degraded":false,"recommendations":[{"name":"生椰拿铁",...}]}}

# 停掉 Python 服务再调：
# 约 2 秒连接失败后返回降级：
# {"code":200,"message":"success","data":{"code":200,"message":"AI 服务繁忙，已为你展示热销推荐","degraded":true,"recommendations":[{"name":"波霸奶茶",...}]}}
```

## 4. 容灾与降级：调用外部服务的黄金法则

| 原则 | 说明 |
| :--- | :--- |
| **必须设置超时** | 连接超时（短，如 1~2s）+ 读取超时（按业务，如 3~30s）；不设超时 = 线程池被慢下游拖死 = 级联故障 |
| **区分异常类型** | 网络/超时（可重试/降级）、4xx（请求问题，不重试）、5xx（下游故障，有限重试/熔断）；`ResourceAccessException` / `HttpClientErrorException` / `HttpServerErrorException` 都是 `RestClientException` 的子类 |
| **有限重试 + 退避** | 只对幂等请求（GET/查询类推荐）重试；次数 1~2 次 + 退避（如 200ms）；推荐用 **Spring Retry** 或 **Resilience4j Retry**；写操作（下单/支付）绝不盲目重试，除非有幂等键 |
| **熔断（Circuit Breaker）** | 下游连续失败达到阈值后"跳闸"，后续请求直接降级不发网络请求，过一段时间半开试探；**Resilience4j**：`@CircuitBreaker(name="aiService", fallbackMethod="fallback")`。防止线程继续耗在必然失败的调用上 |
| **隔离（Bulkhead）与限流** | 给 AI 单独线程池/信号量（Resilience4j Bulkhead 或 `ThreadPoolTaskExecutor`），别和主业务抢线程；AI 接口按用户限流（Redis 计数器）控制成本 |
| **降级方案** | Python 挂了返回规则/热销推荐（`degraded: true`）；订单主流程绝不因推荐失败而失败；聊天类可返回"客服暂时忙碌，请稍后再试" |
| **异步化长任务** | AI 推理超过几秒：接口先返回任务 ID，后台 MQ/线程池处理完成后查结果或推送；或者流式输出（SSE） |
| **可观测** | 记录调用耗时、成功率、降级次数；Micrometer + Prometheus/Grafana 指标；日志带 traceId 方便跨 Java/Python 追踪（把 traceId 通过 Header 传递） |

**替代技术选型**：

| 方案 | 适用 |
| :--- | :--- |
| `RestTemplate`（本课） | 同步调用，简单直接；处于维护模式（不再加新功能，但长期支持，不会删除） |
| **`RestClient`**（Spring 6.1+ / Boot 3.2+） | RestTemplate 的现代链式替代，同步、更优雅，新项目推荐 |
| **`WebClient`** | 响应式非阻塞（Spring WebFlux），高并发 IO 成长性好；也可以用 `block()` 当同步用但不推荐 |
| **Spring AI** | 直接在 Java 里用 `ChatClient` 调大模型、向量库、工具调用，不必单独部署 Python（模块六） |
| **LangChain4j** | Java 版 LangChain：AiServices、Memory、RAG、Tool 调用 |
| **gRPC / Protobuf** | 服务间高性能二进制 RPC，需要 `.proto` 契约；比 JSON 体积小、序列化快，但调试和跨语言门槛略高 |

## 5. 跨语言调用踩坑速查

| 现象 / 坑 | 原因 | 解决 |
| :--- | :--- | :--- |
| `Connection refused` | Python 没启动 / 端口错 / 在 Docker 里写了 `localhost` | 本地先确认 `curl :8000/health`；容器内用服务名 `http://python-ai:8000` |
| 请求一直卡住不返回 | `RestTemplate` 默认没有超时 | 配 `RestTemplateBuilder.connectTimeout/readTimeout` |
| 415 Unsupported Media Type | 没设 `Content-Type: application/json` | `headers.setContentType(MediaType.APPLICATION_JSON)` |
| 返回 422，以为是参数问题但日志看不懂 | FastAPI/Pydantic 校验错误返回 422 + `detail` 数组 | 看 `responseBody`；Java 侧异常里打印或解析 detail；确认字段类型和范围 |
| Java 反序列化 `priceCents` 为 null/0 | Python 返回 `price_cents`（snake_case），Jackson 默认驼峰 | `@JsonProperty("price_cents")` 或 `@JsonIgnoreProperties` + 命名策略；或统一两端字段名为 snake_case/camelCase 之一 |
| 中文乱码 | 响应字符集不是 UTF-8 | FastAPI 默认 UTF-8；Java 侧设置 `Accept: application/json`；检查 `responseBody` 日志编码 |
| 返回 404 `Not Found` 但路径看着没错 | 末尾多了斜杠、`base-url` 配了多余路径、路由写错 | 对照 FastAPI 的 `/docs` 测试；打印实际请求 URL |
| 接口神秘 500，Python 日志有 traceback | FastAPI 未捕获异常返回 500 + 通用 `Internal Server Error` | 看 Python 服务日志（uvicorn 输出）；`HTTPException` 只用于预期错误 |
| 调一次 AI 后 Tomcat 线程耗尽 | Python 响应极慢，超时设置太大或没设置，线程全部阻塞等待 | 超时 + 熔断 + 独立线程池/限流；异步化长任务 |
| 返回对象里嵌套 `recommendations` 是 null | Java `AiRecommendResponse` 没初始化 List 或字段名不匹配 | 字段初始化 `new ArrayList<>()`；核对 JSON 字段名 |
| Python `async def` 接口里用 `requests` 卡死并发 | 阻塞调用占用事件循环 | 用 `httpx.AsyncClient`；或把端点写成同步 `def`（FastAPI 放线程池执行） |
| AI Key 泄露 | 写死在代码/仓库 | 环境变量 + `.env`（gitignore）；轮换密钥；不要把 Key 转发给前端 |
| 日志里出现了用户隐私/完整 Prompt | 直接把请求响应都打日志 | 脱敏；日志只记录长度、摘要、耗时、traceId |

## 6. 本课小结与思考

- Java + Python 分工：Java 负责网关/鉴权/业务/数据一致性，Python 负责模型/Prompt/检索；HTTP + JSON 通信；Python 服务尽量无状态，不直接写业务库。
- FastAPI：Pydantic 请求模型自动校验（校验失败 422）、`/docs` 自动文档、`--host 0.0.0.0`、sync `def` vs `async def` 区别。
- Java `RestTemplate`：`RestTemplateBuilder` 设 connect/read timeout；`HttpHeaders` + `HttpEntity` + `exchange/postForObject`；区分 `ResourceAccessException`（网络/超时）、4xx、5xx；返回 DTO 用 `@JsonIgnoreProperties` + `@JsonProperty` 处理命名差异。
- 容灾：超时、有限重试（仅幂等）、熔断、隔离限流、降级兜底（`degraded: true`）；跨语言字段命名/状态码 422/编码是高频坑。

**课后思考题**：

1. 为什么推荐接口要返回 `degraded` 字段而不是直接报错 500？→ 推荐是增强功能而非核心流程，降级返回规则推荐保证用户体验与系统可用性；前端可根据 `degraded` 提示"AI 推荐暂不可用，展示热销榜"，比直接报错更友好。
2. `RestTemplate` 的 `exchange` 和 `postForObject` 有什么区别？→ `exchange` 返回 `ResponseEntity`，可以拿到完整 HTTP 状态码和响应头，也能指定任意 HTTP 方法；`postForObject` 直接返回反序列化后的响应体，状态码非 2xx 时抛异常、无法细看响应头。
3. Python 服务返回了 422，Java 侧应该重试吗？为什么？→ 不应该，422 是请求参数校验失败，是调用方数据问题，重试不会变好；应记录并修代码/参数，只有网络超时和 5xx 才考虑有限重试。
4. 如果 Python AI 推理一条要 30 秒，而 Java 接口读超时设 10 秒，会发生什么？如何设计？→ 每次调用都会超时降级、AI 白算；应改成长耗时异步：提交任务拿 taskId（或 MQ 异步处理），前端轮询或 SSE 推送，或直接用流式接口把首字节尽快返回并设置合理超时。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
