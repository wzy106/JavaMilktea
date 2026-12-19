# 🧋 奶茶星球 MilkTea Planet

> 按 `notes/` 分层笔记搭建的「智能点单 + AI 客服」全栈项目（**v0.7.0 核心已完成**：OpenCode Go 真模型 + 流式、Qdrant 真实向量入库、混合检索、评估、护栏/会话、缓存/限流/熔断、可观测指标，详见文末与 `../notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`）。
>
> 👋 **第一次看这个项目？** 先看 [新手上路指南](../notes/00-新手上路指南.md) —— 从「跑起来玩一遍 → 架构地图 → 三条请求链路 → 选学习路线」带你入门。

## 模块

| 目录 | 技术 | 说明 |
| :--- | :--- | :--- |
| `backend/` | Java 21 + Spring Boot 3 + MyBatis + Redis + RabbitMQ + Security/JWT + AOP | 业务后端（REST API） |
| `ai-service/` | Python 3.11+ + FastAPI | AI 推荐 + RAG 智能客服（含 SSE 流式） |
| `frontend/` | Vue 3 + Vite + Element Plus + Pinia + Vue Router + Axios | 正式前端工程 |
| `sql/` | MySQL 8 | 建库建表 + 初始数据 |
| `docker-compose.yml` | Docker Compose | 一键启动 MySQL / Redis / RabbitMQ / Python AI / Java / Nginx 前端 |

## 本地启动（开发）

```bash
# 1. 基础设施
docker compose up -d mysql redis rabbitmq

# 2. 初始化数据库（首次空卷自动执行；若已有卷可手动导入）
docker compose exec -T mysql mysql -uroot -p123456 < sql/init.sql

# 3. Python AI 服务（:8000）
cd ai-service
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn ai_service:app --host 0.0.0.0 --port 8000 --reload

# 4. Java 后端（:8080）
cd backend
./mvnw spring-boot:run        # Windows: mvnw.cmd spring-boot:run

# 5. 前端（:5173）
cd frontend
npm install
npm run dev
```

访问 `http://localhost:5173`（前端）、`http://localhost:8080`（后端 API）、`http://localhost:8000/docs`（AI 服务文档）、`http://localhost:15672`（RabbitMQ 管理后台 admin/admin123）。

## 一键构建

```bash
# 后端：编译 + 单元测试 + 打包 target/milktea-planet-backend-0.7.0.jar
cd backend && ./mvnw clean package

# 前端：依赖安装 + Vite 生产构建 -> frontend/dist
cd frontend && npm ci && npm run build

# Python：语法检查
python -m compileall ai-service

# 容器编排配置校验
docker compose config -q
```

## 全部容器一键启动

```bash
docker compose up -d --build
# 浏览器访问 http://localhost
```

## 对应笔记

- 新手上路指南：`../notes/00-新手上路指南.md`
- 项目总览与学习路线：`../notes/00-项目总览与学习路线.md`
- **AI 工程化实战（第二册，v0.7 升级指南）**：`../notes/07-模块七-AI工程化实战/README.md` —— 真模型流式、向量库/Qdrant、混合检索+Rerank、评估、安全、限流容错、Spring AI/LangChain4j、Agent/MCP、可观测性与上线。**v0.7 核心（P1–P7）已按该模块落地，实测记录见 `../notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。**
- 后端：第 1–22 课；AI 服务：第 23、25 课；容器化：第 24 课；前端：第 26 课
- 附录：数据库脚本、依赖清单、配置对照、踩坑速查、面试题、验收清单、AI 工程化术语与上线清单（`../notes/08-附录/`）

## 默认账号

初始 SQL 中预置了会员与管理员账号（密码均为 `123456`，使用 BCrypt 哈希存储），可直接登录体验；也可以调用 `/api/auth/register` 注册新会员。

| 手机号 | 昵称 | 角色 |
| :--- | :--- | :--- |
| `13800000001` | 小甜 | MEMBER |
| `13800000002` | 店长 | ADMIN |

## 项目骨架与职责

```text
milktea-planet/
├── backend/                       # Spring Boot 3.3.5 + Java 21
│   ├── pom.xml / mvnw / mvnw.cmd  # Maven Wrapper（Maven 3.9.9）
│   ├── Dockerfile                 # 多阶段：Maven 构建 -> JRE 运行
│   └── src/main/java/com/milktea/planet/
│       ├── MilkTeaPlanetApplication.java
│       ├── common/                # Result<T>、ErrorCode、全局异常处理
│       ├── exception/             # BusinessException
│       ├── entity/                # Member / Drink / Order / OrderItem / ChatHistory
│       ├── dto/                   # 请求与响应 DTO（含 Bean Validation 注解）
│       ├── mapper/                # MyBatis 接口（对应 resources/mapper/*.xml）
│       ├── service/ + impl/       # Auth / Drink / Order 业务逻辑（@Transactional）
│       ├── controller/            # /api/auth、/api/drinks、/api/orders、/api/ai
│       ├── security/              # JwtUtils、JwtAuthenticationFilter
│       ├── config/                # Security、CORS、RestTemplate、RabbitMQ、线程池
│       ├── client/                # 调 Python AI 的 RestTemplate 客户端 + SSE 流式转发
│       ├── mq/                    # 支付事件发布 + 发券/积分消费者（手动 ACK + 幂等）
│       ├── task/                  # @Scheduled 超时订单取消（每分钟）
│       ├── annotation/aspect/     # @OperationLog 审计切面
│       └── properties/            # ai.service 配置绑定
├── ai-service/                    # FastAPI
│   ├── ai_service.py              # /health、/api/ai/recommend、/api/rag/chat、/api/rag/chat/stream
│   ├── knowledge_base.py          # 门店知识库 + 关键词/二元组检索
│   ├── requirements.txt / Dockerfile
├── frontend/                      # Vue 3 + Vite 6 + Element Plus
│   ├── src/
│   │   ├── api/                   # Axios 实例（拦截器）+ 各业务 API + askAiStream
│   │   ├── stores/auth.js         # Pinia 登录态
│   │   ├── router/index.js        # 路由 + 登录守卫
│   │   ├── layouts/MemberLayout.vue
│   │   └── views/                 # Login / DrinkList / OrderList / AiChat
│   ├── nginx.conf / Dockerfile / vite.config.js
├── sql/init.sql                   # 建库建表 + 初始饮品/会员/管理员
└── docker-compose.yml             # mysql / redis / rabbitmq / python-ai / java-backend / frontend
```

### 当前骨架已实现的功能

- 认证：注册、登录（BCrypt + JWT）、JWT 过滤器、角色路由鉴权、CORS；`/api/drinks` 的 GET 公开、管理接口仅 ADMIN。
- 饮品：列表/搜索/分类、详情（Redis Cache-Aside，Redis 不可用时自动回退数据库）、新增、改库存。
- 订单：事务下单（条件扣库存防超卖）、我的订单、订单详情（归属校验防越权）、模拟支付（事务提交后发 RabbitMQ 事件）、取消订单/超时自动取消（回补库存）。
- MQ：Topic 交换机 + 发券/积分/打小票队列 + 死信队列；消费者手动 ACK、Redis + 唯一索引幂等。
- AI：Java 网关调用 Python 推荐/RAG 接口（超时、异常降级）；SSE 流式转发（JDK HttpClient + SseEmitter）；按会员 Redis 限流（10 次/分钟）；聊天记录落库。
- 前端：登录/注册、菜单点单、我的订单（支付/取消）、AI 客服流式打字机 + Markdown 安全渲染 + 来源引用；Axios 拦截器、Pinia、路由守卫。
- 可观测/运维：Actuator health、AOP 操作审计日志、定时任务线程池、优雅停机线程池配置；Dockerfile 与 Compose 六服务编排。

### v0.6 骨架阶段的有意简化（v0.7 已解决大部分，剩余见文末）

- 定时任务未接入 ShedLock/XXL-JOB（多实例部署时依赖条件更新幂等兜底，见笔记第 22 课）。
- 发券/积分消费者为最小可用实现；生产可补充本地消息表（Outbox）与延迟重试（笔记第 19 课）。
- 登出暂未接入 Redis JWT 黑名单（笔记第 20 课扩展）。
- 前端 AI 客服页默认走流式接口，暂未自动回退到非流式 `/api/ai/chat`；可按需在 `onError` 中补充。
- 自动生成的单元测试目前覆盖 JWT 工具类（3 个用例）；其余业务测试可按第 22 课加餐继续补齐。

## 构建验证记录

- 后端：`./mvnw clean package` ✅ —— 57 个 Java 源文件编译通过，`JwtUtilsTest` 3/3 通过，产出 `backend/target/milktea-planet-backend-0.7.0.jar`（Spring Boot 可执行 JAR）。
- 前端：`npm install && npm run build` ✅ —— Vite 6 生产构建成功，产出 `frontend/dist/`（含按路由拆分的 JS/CSS 资源；Element Plus 全量引入使主 chunk 较大，可按需引入优化）。
- Python：`python -m py_compile` ✅ + venv 安装依赖后用 FastAPI TestClient 冒烟测试通过（健康检查、推荐、RAG 命中/未命中、SSE 流式事件）。
- Compose：`docker compose config -q` ✅ 配置校验通过。

## 容器端到端联调记录（Docker Desktop）

已在 Docker Desktop 中执行 `docker compose up -d --build`，6 个服务全部启动成功（mysql / redis / rabbitmq / python-ai 健康检查通过，java-backend 监听 8080，frontend Nginx 监听 80）：

| 验证项 | 结果 |
| :--- | :--- |
| 前端页面 `http://localhost/` | ✅ HTTP 200，返回「奶茶星球 · MilkTea Planet」SPA |
| 后端健康检查 `http://localhost:8080/actuator/health` | ✅ `{"status":"UP"}` |
| Nginx `/api` 反向代理 + 种子会员登录（13800000001 / 123456） | ✅ 200，返回 JWT 与中文昵称「小甜」 |
| 未登录访问 `/api/orders/my` | ✅ HTTP 401 + 统一 `Result` JSON |
| 普通会员访问管理员接口 `POST /api/drinks` | ✅ HTTP 403 + 统一 `Result` JSON |
| 菜单列表 / 详情缓存 | ✅ 返回 3 款中文饮品；详情写入 Redis `milktea:drink:1`（TTL ~35 分钟） |
| 下单 → 扣库存 → 模拟支付 | ✅ 订单 `PAID`、库存 100→98、总价 3100 分；RabbitMQ 消费者成功发券（500 分）、加积分（31 分并写流水） |
| 下单 → 取消 | ✅ 订单 `CANCELLED`，库存回补 |
| AI 推荐（Java → Python） | ✅ `生椰拿铁`，`degraded=false` |
| RAG 客服（非流式） | ✅ 命中《优惠券使用规则》等来源；无关问题 `hit=false` 拒答 |
| RAG 客服 SSE 流式（Nginx → Java SseEmitter → Python StreamingResponse） | ✅ `text/event-stream`，21 个 delta 事件 + done 事件（约 0.7s 分块到达），带来源引用 |
| 管理员新增饮品 / 修改库存 | ✅ 创建成功、库存更新成功 |
| 参数校验（非法手机号/短密码） | ✅ HTTP 400 + 字段级校验信息；注册新会员成功 |

联调中修复并同步回笔记的两个问题：
1. 后端 Dockerfile 中 `COPY` 落到 `/app/app.jar`，`chown` 原先误写为 `/app.jar`，已修正为 `/app/app.jar`。
2. `sql/init.sql` 顶部增加 `SET NAMES utf8mb4;`，避免 MySQL 初始化客户端按 latin1 处理导致中文双写编码乱码。

> 联调完成后已重新导入 `sql/init.sql` 并清空 Redis，数据库恢复到初始干净状态（饮品库存 100/80/60，仅保留 2 个种子账号）。
> 停止项目：`docker compose down`；连数据卷一起清空：`docker compose down -v`。

## 🔌 OpenCode Go 接入配置（已接入，Key 在本地 .env）

项目已按你的 OpenCode Go 套餐预置好配置（来自 `https://opencode.ai/zen/go/v1/models` 的模型元数据与 `https://opencode.ai/docs/console/go/`）：

| 项 | 值 | 说明 |
| :--- | :--- | :--- |
| OpenAI 兼容 Base URL | `https://opencode.ai/inference/go/openai/v1` | 对话与 Embedding 同端点 |
| LLM 模型 | `deepseek-v4.1-flash` | 1M 上下文；也支持 `deepseek-v4-pro`、`glm-5.3`、`kimi-k3` 等（按套餐可用为准） |
| OpenCode 必需请求头 | `x-opencode-session: <稳定会话ID>`、清晰的 `User-Agent` | 已在 `llm_client.py` 支持（`LLM_SESSION_HEADER=x-opencode-session`、`LLM_USER_AGENT=milktea-planet-ai/0.7.0`）；缺少会被网关 400 `MissingSessionID` |
| Embedding 模型 | `qwen3-embedding-8b`，`dimensions=1024` | 与 `LLM_*` 同一把 Key；`EMBEDDING_API_KEY` 留空时自动复用 `LLM_API_KEY`；`EMBEDDING_SEND_DIMENSIONS=true` |
| 流式参数 | `LLM_STREAM_INCLUDE_USAGE=false` | 不发送 `stream_options`，避免兼容网关拒绝 |
| 配置文件 | `milktea-planet/.env`（已 `.gitignore`） | 用户已填入 `LLM_API_KEY` → `/health` 返回 `llm_enabled:true`（Key 不提交/不展示） |

### 👉 配置步骤（本机已填好 Key；换机器/重装时照做）

1. 打开 `C:\Users\wzyls\Desktop\JavaLearn\milktea-planet\.env`，找到 `LLM_API_KEY=` 这一行：

   ```dotenv
   LLM_API_KEY=
   ```

   粘贴 OpenCode Go 的 Key（`oc_sk_` 开头；可在 CC Switch「编辑 OpenCode Go」点“复制”，或 OpenCode 控制台获取）。`EMBEDDING_API_KEY` 留空即可（自动复用）。
2. 重建容器使环境变量生效：

   ```bash
   cd C:\Users\wzyls\Desktop\JavaLearn\milktea-planet
   docker compose up -d python-ai
   curl -s http://localhost:8000/health
   # 应看到 "llm_enabled":true
   ```
3. 验证真模型：
   - 用浏览器/接口调 AI 客服，回答正常且 `degraded=false`；
   - 终端 `docker compose logs -f python-ai` 应看到 `[LLM] model=deepseek-v4.1-flash usage=...`。
4. 配好 Key 后，真正入库 Embedding 向量（会覆盖当前伪向量）：

   ```bash
   cd ai-service
   .venv/Scripts/python.exe ingest.py
   ```

> ⚠️ **套餐边界**：OpenCode Go 文档写明它面向 OpenCode 及其他 coding agent 类流量，并有滥用监控与 5 小时/周/月额度（Go $10/月套餐）。用于学习项目/日常开发通常没问题；若将来做高并发线上客服，建议换正式按量 API（DeepSeek / 通义 / 硅基流动等），不要用编程订阅扛业务流量。
> ⚠️ 不要把 `.env` 或 Key 提交 Git / 贴到聊天里；`.env` 已在 `.gitignore` 中。

## v0.7 AI 工程化升级完成情况（2026-12-19 实测）

> 详细实录、OpenCode Go 接口实测、配置与差异见笔记附录：`../notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。

| 阶段 | 已落地内容（文件） | 实测结果 |
| :--- | :--- | :--- |
| **P1 真模型 + 流式** | `llm_client.py`、`prompts.py`、`ai_service.py`（OpenCode Go OpenAI 兼容、`x-opencode-session`、User-Agent、关闭 `stream_options`、真 `stream=True`、降级 mock） | `/health` `llm_enabled=true`；真实非流式带 [1] 引用；SSE 首 delta ~2.3s |
| **P2 真实向量入库** | `chunking.py`、`embeddings.py`（`qwen3-embedding-8b` 1024 维）、`vector_store.py`、`ingest.py`；Compose 新增 `qdrant` | 6 篇知识 → 6 chunk（真实向量，幂等）；相关题余弦 0.58~0.69，无关题 ≤0.36 |
| **P3 混合检索/Rerank** | `bm25_index.py`（纯 Python BM25+jieba）、`fusion.py`（RRF）、`query_rewrite.py`（多轮改写）、`rerank.py`（可选）、`context_builder.py`、`retrieval.py` | 向量∥BM25→RRF→Top3；向量失败降级 BM25→旧关键词；Rerank 未配置自动跳过，失败保留 RRF |
| **P4 评估** | `evaluation/dataset.jsonl`（15 条）、`metrics.py`、`evaluate_retrieval.py`、`evaluate_generation.py`、`reports/*.json` | 检索 Hit/Recall/MRR/NDCG@3 = **1.000**，拒答 100%；生成拒答准确率 **1.000**、有回答题引用率 100%、平均 5.14s |
| **P5 护栏/多轮** | `guardrails.py`（注入检测/脱敏/输出清理/引用校验）、`session_store.py`（Redis 6 条/TTL30min，内存兜底）、Java/前端透传 `sessionId` | 多轮追问正确指代；注入请求返回 HTTP 400（经 Java 统一 Result） |
| **P6 缓存/限流/容错** | `cache.py`（版本化精确缓存）、`rate_limit.py`（Redis Lua 令牌桶）、`KB_VERSION`；Java `AiResilienceService`（Resilience4j 熔断/重试/fallback，4xx 不重试） | 同问题缓存 **5.01s→0.05s**；停 Python 后 Java **2.39s** 返回 `degraded=true` 友好兜底，重启自动恢复 |
| **P7 可观测** | `telemetry.py` + `GET /metrics`（请求/延迟/降级/缓存/护栏/Token/成本） | `/metrics` 可采集全部核心指标（完整 Prometheus/Grafana/Jaeger 栈尚未部署） |
| **P8 交付** | Compose 7 服务全栈；`.github/workflows/ci.yml`（未在 GitHub 实跑）；Dockerfile Maven/PyPI 镜像与 BuildKit 缓存；32 个 Python 单测 | `docker compose up -d --build` 全栈健康；`unittest` 32/32 通过；后端 `mvnw package` / 前端 `npm run build` 通过 |

### 当前运行与数据状态

- 7 个容器：`milktea-mysql / redis / rabbitmq / qdrant / ai / java / frontend` 全 Up（mysql/redis/rabbitmq/ai healthy）。
- OpenCode Go Key 在本地 `.env`（已 `.gitignore`，不要提交/打印）；`LLM_MODEL=deepseek-v4.1-flash`，`EMBEDDING_MODEL=qwen3-embedding-8b`。
- 数据库为初始种子数据；Qdrant 已用真实 Embedding 入库 6 个 chunk（`milktea_kb_current`，1024 维）。

### 仍未完成（后续可选）

- 接入外部 Rerank 服务（OpenCode Go 未提供 rerank 模型；配置 `RERANK_URL` 即自动启用）。
- Ragas / LLM-as-Judge 生成评估（目前是离线轻量脚本）；评估集从 15 条扩充到 50~100+ 并回流线上坏例。
- 完整可观测栈：Compose 增加 Prometheus/Grafana/Jaeger、Java 自定义 Micrometer/OTel 指标、告警规则。
- 👍/👎 反馈 API + `ai_feedback` 表 + 前端按钮；Qdrant Alias 蓝绿自动切换（当前靠 `KB_VERSION` + 重入库）；登录失败限流 / JWT 黑名单；HTTPS / K8s / 灰度。
- 补充 Java 侧 4xx/熔断单测。
