# 🧋 奶茶星球 MilkTea Planet

> 按 `notes/` 分层笔记搭建的「智能点单 + AI 客服」全栈项目（**v0.7.0 核心 + 2026-12-20 增补已完成**：OpenCode Go 真模型 + 流式、Qdrant 蓝绿 Alias 入库、混合检索、评估、护栏/会话、缓存/限流/熔断、登录锁定/登出黑名单、反馈闭环、Prometheus/Grafana 可选观测栈，详见文末与 `../notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`）。
>
> 👋 **第一次看这个项目？** 先看 [新手上路指南](../notes/00-新手上路指南.md) —— 从「跑起来玩一遍 → 架构地图 → 三条请求链路 → 选学习路线」带你入门。

## 模块

| 目录 | 技术 | 说明 |
| :--- | :--- | :--- |
| `backend/` | Java 21 + Spring Boot 3 + MyBatis + Redis + RabbitMQ + Security/JWT + AOP | 业务后端（REST API） |
| `ai-service/` | Python 3.11+ + FastAPI | AI 推荐 + RAG 智能客服（含 SSE 流式） |
| `frontend/` | Vue 3 + Vite + Element Plus + Pinia + Vue Router + Axios | 正式前端工程 |
| `sql/` | MySQL 8 | 建库建表 + 初始数据；`sql/migrations/` 为已有库升级脚本（如 `V2__ai_feedback.sql`） |
| `observability/` | Prometheus / Grafana | 可选观测栈配置（`--profile observability` 启用，抓取 Python `/metrics` 与 Java `/actuator/prometheus`） |
| `docker-compose.yml` | Docker Compose | 一键启动 MySQL / Redis / RabbitMQ / Qdrant / Python AI / Java / Nginx 前端（+ 可选 Prometheus / Grafana） |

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
- 安全加固：登录失败 5 次锁定 15 分钟（`LoginAttemptService`，Redis 计数、fail-open）；登出把 jti 写入 Redis 黑名单（TTL=Token 剩余有效期），过滤器验签后校验黑名单。
- 饮品：列表/搜索/分类、详情（Redis Cache-Aside，Redis 不可用时自动回退数据库）、新增、改库存。
- 订单：事务下单（条件扣库存防超卖）、我的订单、订单详情（归属校验防越权）、模拟支付（事务提交后发 RabbitMQ 事件）、取消订单/超时自动取消（回补库存）。
- MQ：Topic 交换机 + 发券/积分/打小票队列 + 死信队列；消费者手动 ACK、Redis + 唯一索引幂等。
- AI：Java 网关调用 Python 推荐/RAG 接口（超时、异常降级）；SSE 流式转发（JDK HttpClient + SseEmitter）；按会员 Redis 限流（10 次/分钟，Lua 原子计数）；非流式/流式聊天记录均落库并返回 `historyId`；`POST /api/ai/feedback` 👍/👎 反馈闭环（`ai_feedback` 表，幂等 upsert）。
- AI 工程化：OpenCode Go 真模型（`deepseek-v4.1-flash`）+ SSE 真流式；Qdrant 蓝绿 Alias 知识入库（`ingest.py --version v2` 构建 → `--switch` 切换/回滚，缓存自动跟随 Alias 失效）；BM25+向量 RRF 混合检索与阈值过滤（`VECTOR_MIN_SCORE=0.40`、`BM25_MIN_SCORE=2.0`）；护栏/会话/缓存/令牌桶；流式 usage 解析 + 无 usage 时字符近似估算；评估集 60 条（53 条知识问答 + 7 条拒答，含 4 条多轮追问）。
- 前端：登录/注册、菜单点单、我的订单（支付/取消）、AI 客服流式打字机 + Markdown 安全渲染 + 来源引用 + 流式失败自动回退非流式 + 👍/👎 反馈；Axios 拦截器、Pinia、路由守卫；Element Plus 按需引入。
- 可观测/运维：Python `/metrics` + Java `/actuator/prometheus`（Micrometer 自定义 `milktea_ai_chat_requests_total`、`milktea_ai_feedback_total`）；Compose `--profile observability` 一键启动 Prometheus + Grafana（自动配置数据源、看板与告警规则）；Actuator health、AOP 审计、定时任务线程池、Dockerfile 与 Compose 编排。

### v0.6 骨架阶段的有意简化（v0.7 已解决大部分，剩余见文末）

- 定时任务未接入 ShedLock/XXL-JOB（多实例部署时依赖条件更新幂等兜底，见笔记第 22 课）。
- 发券/积分消费者为最小可用实现；生产可补充本地消息表（Outbox）与延迟重试（笔记第 19 课）。
- 登出暂未接入 Redis JWT 黑名单（笔记第 20 课扩展）。
- 前端 AI 客服页默认走流式接口，暂未自动回退到非流式 `/api/ai/chat`；可按需在 `onError` 中补充。
- 自动生成的单元测试目前覆盖 JWT 工具类（3 个用例）；其余业务测试可按第 22 课加餐继续补齐。

## 构建验证记录

- 后端：`./mvnw clean package` ✅ —— **70 个 Java 主源文件**编译通过，**12 个测试类 48 个用例全部通过**（`JwtUtilsTest` 3、`AiServiceClientTest` 3、`AiResilienceServiceTest` 4、`TokenBlacklistServiceTest` 4、`JwtAuthenticationFilterTest` 3、`AuthControllerTest` 3、`LoginAttemptServiceTest` 5、`FeedbackServiceTest` 5、`ChatHistoryServiceTest` 4、`TraceIdFilterTest` 3、`OutboxServiceTest` 6、`SchedulerLockServiceTest` 5），产出 `backend/target/milktea-planet-backend-0.7.0.jar`（Spring Boot 可执行 JAR）。
- 前端：`npm ci && npm run build` ✅ —— Vite 6 生产构建成功，产出 `frontend/dist/`；Element Plus 改为 **`unplugin-auto-import` + `unplugin-vue-components` 按需引入**，主 chunk 从 >1MB 降至约 129KB（无体积告警）。
- Python：`python -m py_compile` ✅ + **69 个 unittest 全部通过**（原 32 个 + 流式 usage 解析、Alias/蓝绿命名、Token 估算、KB 版本联动 15 个 + 基线对比/Embedding 缓存 8 个 + 门禁配置/摘要/坏例导出/护栏评估/流式与 Judge 解析/TraceId 10 个 + 旧集合前缀 1 个 + Judge 独立模型/双评审一致性 3 个）。
- Compose：`docker compose config -q` ✅ 配置校验通过（含 `observability` profile）。
- 统一脚本：`./scripts/verify.sh` ✅（Python 69 + Java 48 + 前端构建 + Compose 校验）；`./scripts/eval.sh --mock` ✅（护栏 + 检索 + 生成 + 流式，离线约 28s）；`./scripts/eval.sh --real --streaming-only --judge --judge-limit 3 --compare-model kimi-k3` ✅（真实流式 + 双评审小样本，基线/阈值门禁通过）；`scripts/fault_drill.py` ✅（故障演练约 11.5s）；k6 `scripts/loadtest.js` ✅（短压测 106 请求 0 失败）。
- 接入真实 OpenCode Go + Qdrant：Embedding 入库 6 chunk、检索评估 60 条 Hit/Recall@3 = 1.000、MRR@3 = 0.991、NDCG@3 = 0.993（拒答召回 1.000、误拒答 0）、全栈端到端验证通过（见下节）。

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
| 评审模型（LLM-as-Judge） | `JUDGE_MODEL=glm-5.3`（默认） | 与生成模型 `deepseek-v4.1-flash` 解耦以降低自评偏差；`JUDGE_BASE_URL`/`JUDGE_API_KEY` 留空复用 `LLM_*`；`JUDGE_TEMPERATURE=0`、`JUDGE_MAX_TOKENS=800`；`--compare-model kimi-k3` 可做双评审对比 |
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
| **P4 评估** | `evaluation/dataset.jsonl`（**60 条**：53 条知识问答 + 7 条应拒答，含 8 条 hard、4 条多轮追问）、`metrics.py`、`evaluate_retrieval.py`、`evaluate_generation.py`（支持多轮回放）、`reports/*.json` | 60 条检索评估 Hit/Recall@3 = **1.000**、MRR@3 = 0.991、NDCG@3 = 0.993，拒答召回 1.000、误拒答 0；生成评估结果见下方“评估集扩充”小节 |
| **P5 护栏/多轮** | `guardrails.py`（注入检测/脱敏/输出清理/引用校验）、`session_store.py`（Redis 6 条/TTL30min，内存兜底）、Java/前端透传 `sessionId`（兼容 `session_id`） | 多轮追问正确指代；注入请求返回 HTTP 400；流式多轮经 `sessionId` 参数生效（已修复前端参数名不一致） |
| **P6 缓存/限流/容错** | `cache.py`（版本化精确缓存）、`rate_limit.py`（Redis Lua 令牌桶）、`KB_VERSION` + Qdrant Alias 蓝绿；Java `AiResilienceService`（Resilience4j 熔断/重试/fallback，4xx 不重试）；Java 限流改 Lua 原子计数 | 同问题缓存 **4.53s→0.03s**；蓝绿 v2 构建→切换→回滚 v1 成功；停 Python 后 Java 返回 `degraded=true` 友好兜底 |
| **P7 可观测** | `telemetry.py` + `/metrics`（请求/延迟/降级/缓存/护栏/Token/成本/`ai_llm_usage_estimated_total`）；Java Micrometer `/actuator/prometheus`；Compose `observability` profile（Prometheus + Grafana + 告警规则 + 自动看板） | Prometheus 三个 target 全部 up，`ai_requests_total` / `ai_tokens_total` / `milktea_ai_chat_requests_total` 可查；Grafana 自动加载「MilkTea Planet · AI 全栈概览」看板 |
| **P8 交付** | Compose 7 服务全栈 + 可选观测栈；`.github/workflows/ci.yml`（含 Qdrant 服务 + `scripts/eval.sh --mock`；**GitHub Actions 实跑通过**：`milktea-planet-ci #1` @ `8a71270`，4 job 全绿约 44s）；Dockerfile Maven/PyPI 镜像与 BuildKit 缓存；**69 个 Python 单测 + 48 个 Java 单测**；`scripts/verify.sh`、`scripts/eval.sh`、`scripts/fault_drill.py`、`scripts/loadtest.js` | `docker compose up -d --build` 全栈健康；后端/前端/Python 测试全部通过；统一脚本验证通过 |

### 2026-12-20 增补（v0.7.0 迭代）

- **Bug 修复**：前端流式参数原来发送 `session_id` 而 Java 接收 `sessionId`，导致流式多轮会话 ID 丢失；现在前后端统一 `sessionId`，Java 同时兼容 `session_id`。流式问答也会写入 `chat_history`（done 事件注入 `historyId`）。
- **安全**：`TokenBlacklistService` + 过滤器校验 `jti`（登出立即失效，Redis 不可用 fail-open）；`LoginAttemptService` 连续失败 5 次锁定 15 分钟；`/api/ai/chat` 限流用 Lua 原子 `INCR+EXPIRE`。
- **反馈闭环**：`ai_feedback` 表（`sql/migrations/V2__ai_feedback.sql`）+ `POST /api/ai/feedback`（归属校验、±1 校验、幂等 upsert）+ AI 客服页面 👍/👎；Micrometer `milktea_ai_feedback_total{rating}`。
- **蓝绿知识更新**：`ingest.py` 支持 `--version / --no-switch / --switch / --status`，物理集合 `milktea_kb_v{N}` + Alias `milktea_kb_current` 原子切换；运行时 `active_kb_version()` 优先读 Alias 目标作为缓存版本（30s 短缓存），切 Alias 后缓存自动失效；已验证 v1 → v2 → v1 切换与回滚。
- **检索校准**：`BM25_MIN_SCORE=2.0` 过滤弱词重合噪声（36 条子集校准：相关题 top1 ≥2.63，误命中 1.64；扩展到 60 条后检索评估仍全部通过），拒答召回从 0.8 提升至 1.0。
- **流式计量**：`LLMClient.stream_chat` 支持解析流末尾 usage chunk（实测 OpenCode Go 即使不发 `stream_options` 也会返回 usage）；无 usage 的网关按字符近似估算并打 `estimated` 指标。
- **观测栈**：Java 增加 `micrometer-registry-prometheus` 与自定义 AI 指标；`observability/` 提供 Prometheus 抓取配置、告警规则、Grafana 数据源/看板自动配置。
- **前端**：流式失败（非 4xx）自动回退非流式 `/api/ai/chat` 一次；Element Plus 按需引入大幅减小体积。
- **测试**：Java 测试从 3 个扩展到 48 个（4xx 映射、熔断 fallback、黑名单/过滤器、登录锁定、反馈归属/幂等、聊天落库、TraceId 过滤器、Outbox 重试/投递、定时任务分布式锁）；Python 69 个（含 P0 基线/缓存、P1 门禁/摘要/坏例/护栏/流式/Judge/TraceId、P2 旧集合前缀与 Judge 独立模型/双评审一致性单测）。

**本次实测摘要（2026-12-20，Docker 全栈 + 真实 OpenCode Go）**：

| 验证项 | 结果 |
| :--- | :--- |
| 登录失败锁定 | 连续 5 次 401，第 6 次 429；清理计数后恢复 401 |
| 登出黑名单 | 登出后旧 Token 调 `/api/orders/my` 返回 401，另一 Token 仍 200 |
| 非流式对话 + 缓存 | 首次 4.53s `hit=true degraded=false historyId=1`；重复问题 0.03s 答案一致 |
| 流式 + 多轮 | `sessionId` 参数写入 Redis 会话（LLEN=4）；追问「那优惠券呢？」正确回答 24 小时返还；done 带 `historyId` 且落库 |
| 兼容 `session_id` | 旧参数名同样能建立会话（Redis key 存在） |
| 反馈闭环 | 创建 200 → 改评价 upsert（rating=-1，comment 持久化）→ rating=2 返回 400 → 他人记录 403 → 不存在 404 |
| 蓝绿入库 | 真实 Embedding 入库 `milktea_kb_v1`（6 chunk）并迁移旧同名集合 → Alias；`v2` 构建/切换/回滚 v1 均通过 |
| 检索评估（60 条） | `Hit/Recall@3=1.000`、`MRR@3=0.9906`、`NDCG@3=0.993`，`abstain_recall=1.000`（7/7），`false_abstain_rate=0.000`，`[GATE PASS]`；过程中 1 次向量检索异常自动降级 BM25 |
| 生成评估（60 条，真实 LLM） | `errors=0`、`refusal_accuracy=1.000`（7/7 拒答正确）、`citation_rate=0.883`（53/53 有回答题带 `[n]` 引用）、平均关键词覆盖 0.825、`degraded_rate=0`、平均延迟 2.68s，`[GATE PASS]`；4 条多轮全部命中并带引用 |
| 容错 | 停 `python-ai` 后非流式 200 + `degraded=true` 且落库（historyId=6）；流式返回 `type=error` 事件；重启恢复 healthy |
| 观测栈 | Prometheus 抓取 `milktea-ai` / `milktea-java` / `prometheus` 全部 up；`milktea_ai_chat_requests_total`、`milktea_ai_feedback_total` 有数据；Grafana 11.4.0 自动加载看板；服务验证后已停止（按需启动） |
| 数据清理 | 测试产生的 `chat_history` / `ai_feedback` 已清空，Redis `FLUSHDB`；Qdrant Alias `milktea_kb_current → milktea_kb_v1`（6 points） |

### 评估集扩充与重跑（2026-12-20）

- `ai-service/evaluation/dataset.jsonl` 由 36 条扩到 **60 条**：53 条知识问答 + 7 条应拒答；覆盖 KB001–KB006（每篇 8~11 题）；难度 easy 30 / medium 22 / hard 8；含 **4 条带 `history` 的多轮追问**（q053–q056）；业务分类：积分 10、优惠券 11、会员 7、配送 9、订单 5、退款 3、甜度 8、拒答 7。
- `evaluate_generation.py` 支持多轮样本：同一 session 先回放历史用户问题，再发送最终追问；每次运行使用随机 `run_tag` 生成会话 ID，避免重复运行历史污染。
- **检索评估（60 条，真实 Embedding + Qdrant + 真实 LLM 改写）**：`Hit@3=1.000`、`Recall@3=1.000`、`MRR@3=0.9906`、`NDCG@3=0.993`、`abstain_recall=1.000`（7/7）、`false_abstain_rate=0.000`，`[GATE PASS]`；过程中 1 次向量检索异常自动降级 BM25。报告：`evaluation/reports/retrieval_eval.json`。
- **生成评估（60 条，真实 `deepseek-v4.1-flash`，经 Python `/api/rag/chat`）**：`errors=0`、`refusal_accuracy=1.000`、`citation_rate=0.883`（53/53 有回答题均带 `[n]` 引用，7 条拒答无引用）、`avg_keyword_coverage=0.825`、`degraded_rate=0.000`、`avg_latency_s=2.68`，`[GATE PASS]`；4 条多轮追问（q053–q056）全部 `hit=true` 且带引用。报告：`evaluation/reports/generation_eval.json`。
- 说明：真实 Embedding / LLM 顺序调用耗时较长（60 条检索评估约十余分钟、生成评估约数分钟）；评估后已清空 Redis 会话/缓存。

### Loop 工程基础设施（P0，2026-12-20）

- **统一入口脚本**：
  - `scripts/verify.sh`：Python 编译/`ingest.py --dry-run`/69 个单测 → Java 48 个单测 → 前端构建 → Compose 配置校验；不调用任何外部 API。
  - `scripts/eval.sh`：默认 `--mock`（护栏 + 伪 Embedding 检索 + mock 生成 + mock 流式，不消耗 API，需 Qdrant 可用）；`--real`（在 `python-ai` 容器内跑真实 OpenCode Go 并自动回写报告/对比基线）；支持 `--retrieval-only`、`--generation-only`、`--streaming-only`、`--guardrails-only`、`--judge`、`--no-baseline`、`--concurrency N`、`--stream-limit N`、`--judge-limit N`。
- **评估加速**：
  - `evaluate_retrieval.py` 支持 `--concurrency`（默认 4，`EVAL_CONCURRENCY` 可覆盖）；
  - 评估用 Embedding 磁盘缓存 `evaluation/.cache/embeddings.json`（`evaluation/embedding_cache.py`，已 `.gitignore`；`--no-cache` 可关）；
  - 60 条真实检索评估：首次（含 60 次真实 Embedding，并发 4）约 24s，缓存命中后约 13s（仍含 4 条多轮的 LLM 改写），相比原先十余分钟大幅缩短。
- **基线门禁**：`evaluation/baselines/{retrieval_eval,generation_eval}.json` 保存基线，`evaluation/baseline.py` 做相对回退对比（检索：Hit/Recall/MRR/NDCG 下降容忍、拒答召回下降容忍、误拒答上升容忍；生成：拒答/引用/关键词覆盖下降容忍、降级率上升容忍）；样本数变化会要求更新基线（`--no-baseline` 仅用于 mock/调试）。
- **离线 mock 评估实测**（`scripts/eval.sh --mock`，24s，跳过基线）：检索 Hit=0.9434、误拒答 0.0566、拒答召回 1.0；生成拒答准确率 0.95、引用率 0.833（均为无外部 Key 的降级链路）。
- **CI**：`.github/workflows/ci.yml` 的 ai-service job 增加 `qdrant/qdrant:v1.12.4` service 与 `../scripts/eval.sh --mock` 步骤；支持 `workflow_dispatch` 手动触发、`permissions: contents: read`、同分支并发取消、job 超时与前端 Node 22（`unplugin-*` 要求 Node ≥ 20.19）。针对 Windows 上传/检出差异，CI 会对 `mvnw`、`scripts/*.sh` 统一做 LF 归一化并将脚本改为 `bash ../scripts/eval.sh` 调用（不再依赖可执行位），`mvnw` 缺失 wrapper 时回退 runner 自带 `mvn`；`eval.sh --mock` 对 Qdrant 就绪最多重试 30s。已在本机按 Linux 容器/Node 20/22 模拟验证全部 job 步骤（后端 48 测试、前端构建、Python 3.11 的 66 测试 + mock 评估、Compose 校验）；GitHub 实际运行仍需推送最新提交。

### Loop 工程增强（P1，2026-12-20）

- **门禁阈值配置化**：`ai-service/evaluation/gate_thresholds.json` 统一管理检索/生成/护栏/流式/Judge 的绝对阈值与基线容忍度（`gate_config.py` 加载与检查）；`--gate-config` 可覆盖。
- **报告摘要**：`report_summary.py` 在每次评估报告旁生成 `.summary.json` 与 `.summary.md`（指标、门禁结果、失败项、基线 Δ）；已提交当前 `reports/` 下各摘要。
- **护栏评估**：`evaluate_guardrails.py` + `guardrail_cases.jsonl`（35 条：11 注入 / 12 正常 / 4 PII / 5 输出清理 / 3 引用校验），实测全部通过（注入拦截 11/11、正常误杀 0/12、PII/输出/引用均 1.0）；基线 `baselines/guardrail_eval.json`。
- **流式 TTFT 评估**：`evaluate_streaming.py` 采样 `--limit` 条流式调用，统计 done 率、delta 率、TTFT 均值/P95、总耗时、降级率与引用率；真实小样本 4 条：`errors=0`、`done_rate=1.0`、`citation_rate=1.0`、`avg_ttft_s=3.284`、`p95_ttft_s=7.71`、`avg_total_s=3.485`（其中 2 条命中答案缓存近似 0s）；`streaming_eval.*` 已提交。
- **LLM-as-Judge 小样本（独立评审模型 + 双评审对比，2026-12-21）**：`evaluate_judge.py` 支持 `JUDGE_MODEL`（默认 `glm-5.3`，与生成模型 `deepseek-v4.1-flash` 解耦，降低自评偏差）、`JUDGE_BASE_URL`/`JUDGE_API_KEY`（留空复用 `LLM_*`）、`JUDGE_TEMPERATURE=0`、`JUDGE_MAX_TOKENS=800`；`--judge-model` 可覆盖主评审，`--compare-model kimi-k3` 增加第二评审；报告记录 `judge_model`、`judge_prompt_version`、`compare_*`、`judge_agreement`。真实 3 条：主评审 `glm-5.3` `errors=0`、`avg_faithfulness=4.667`、`relevance=5.0`、`clarity=5.0`；对比评审 `kimi-k3` `faithfulness=4.0`、`relevance=5.0`、`clarity=5.0`；双评审 9 对分数一致率 **0.889（8/9）**、平均分差 0.222；`relevance`/`clarity` 一致率 1.0，`faithfulness` 一致率 0.667（q001 中 GLM 给 4 分、Kimi 给 2 分：对“参考答案之外的延伸信息”严格度不同，正好说明独立评审/双评审的价值）；`judge_eval.*` 已更新；阈值见配置，建议 3~5 条控制成本。
- **坏例导出（反馈闭环）**：`export_bad_cases.py` 从 `ai_feedback`（点踩）与可选 `chat_history`（降级/未命中）导出带 `needs_review=true` 的候选 JSONL；自动按规范化问题去重并跳过已在 `dataset.jsonl` 的问题；输出到 `evaluation/candidates/`（已 `.gitignore`）；已用测试数据验证反馈/降级坏例导出与去重。
- **全链路 TraceId**：Java `TraceIdFilter`（沿用合法 `X-Trace-Id` 或生成 32 位 ID、写 MDC、回写响应头、`logging.pattern.console` 带 `[%X{traceId}]`）+ `AsyncConfig` MDC `TaskDecorator`（流式/异步线程继承）+ `AiServiceClient`/`RagStreamClient` 透传；Python `trace.py` 中间件/contextvar，日志统一 `[trace=...]` 前缀，LLM 请求带 `X-Trace-Id`；实测直连 Python、Java 非流式、SSE 流式三路径 trace 在 Java/Python 日志贯通，响应头一致。
- **SLO 与告警**：新增 `observability/SLO.md`（可用性、错误率、P95、TTFT、降级率、成本、护栏等 SLI/SLO + Runbook）；`alerts.yml` 扩展到 **8 条规则**（目标 down、错误率、P95 延迟、降级占比/速率、网关失败、成本、护栏），`promtool check rules` 校验成功、PyYAML 解析通过。
- **CI**：`scripts/eval.sh --mock` 扩展为护栏 + 检索 + 生成 + 流式，本机约 28s 全部通过；CI ai-service job 同步覆盖，GitHub Actions 实跑通过（`milktea-planet-ci #1` @ `8a71270`，4 job 全绿，约 44s）。
- **测试**：Python **69** 个（P1 +10，P2 +1 旧集合前缀，Judge 独立配置/双评审 +3），Java **48** 个（P1 +3 TraceIdFilter，P2 +11 Outbox/SchedulerLock）。

### P2 可靠性、可观测细化与运维演练（2026-12-20）

- **事务性 Outbox 补偿（MQ 可靠性）**：
  - `OrderPaidPublisher` 改为在支付事务内写 `outbox_message`（与订单 `PAID` 同事务原子提交），事务提交后通过 `notifyExecutor` **异步**立即投递一次，不阻塞支付响应；`OutboxRelayTask` 每 5 秒扫描到期 `PENDING` 消息重试；指数退避（5s 起、上限 300s、最多 5 次后标记 `FAILED`）；`spring.rabbitmq.connection-timeout/channel-rpc-timeout=3s` 快速失败。
  - 实测正常支付：outbox `SENT`、retry=0，发券与积分流水正常；**RabbitMQ 宕机演练**：停 RabbitMQ 后支付 HTTP 0.03s 返回 200，outbox 留 `PENDING`；RabbitMQ 恢复后中继自动补发，outbox 变 `SENT`（retry=2），优惠券与积分流水各 1 条。
- **定时任务分布式锁（ShedLock 风格 Redis 实现）**：
  - `SchedulerLockService`：`SET NX EX` 抢锁 + Lua 比对持有者后释放（防误删）；Redis 不可用 fail-open；`OrderTimeoutTask`（TTL 55s）与 `OutboxRelayTask`（TTL 10s）均已接入，多实例部署避免重复执行；新增 5 个单测。
- **阶段指标与 Grafana 细化**：
  - `telemetry.py` 新增 `ai_ttft_seconds`、`ai_retrieval_duration_seconds`、`ai_llm_duration_seconds` 直方图；`ai_service.py` 在检索/LLM/流式首字埋点；
  - Grafana 看板新增 4 个面板（TTFT P95、LLM 耗时 P95、检索耗时 P95、累计成本与 Token 速率），共 **14 个面板**；实测 `/metrics` 计数增长、Prometheus 加载 8 条规则、Grafana 加载 14 面板。
- **压测与故障演练脚本**：
  - `scripts/loadtest.js`（k6：browse + ai_chat 场景，含登录、阈值）；用 `grafana/k6` 跑短压测：106 请求、0 失败、browse P95 ~34ms、ai_chat 命中缓存 ~29ms；
  - `scripts/fault_drill.py`：停止/恢复 `python-ai`，验证非流式降级（2.05s 返回 degraded=true）、SSE 返回 error 事件、重启后恢复；实跑约 11.5s 通过。
- **知识库旧集合清理**：`ingest.py --switch <v> --prune-old` / 入库切换后 `--prune-old` 删除同前缀旧版本物理集合（保留当前目标）；实测清理 `milktea_kb_oldtest` 成功。
- **测试**：Python **69**（+1 旧集合前缀单测），Java **48**（+11：Outbox 6 + SchedulerLock 5；12 个测试类）。
- **说明**：本批 P2 后，剩余 P2/P3 项见文末“仍未完成”。

### 当前运行与数据状态

- 7 个默认容器：`milktea-mysql / redis / rabbitmq / qdrant / ai / java / frontend` 全 Up（mysql/redis/rabbitmq/ai healthy）；可选 Prometheus/Grafana 已停止（`docker compose --profile observability up -d` 可重新启动）。
- OpenCode Go Key 在本地 `.env`（已 `.gitignore`，不要提交/打印）；`LLM_MODEL=deepseek-v4.1-flash`，`EMBEDDING_MODEL=qwen3-embedding-8b`。
- 数据库为初始种子数据（测试产生的聊天/反馈记录已清空）；Qdrant：Alias `milktea_kb_current → milktea_kb_v1`（6 chunk，1024 维真实向量）。
- 已对现有 MySQL 执行 `sql/migrations/V2__ai_feedback.sql` 创建 `ai_feedback` 表；新库由 `sql/init.sql` 一次建好。

### 常用运维命令（v0.7 增补）

```bash
cd C:\Users\wzyls\Desktop\JavaLearn\milktea-planet

# 已有数据库升级（新增 ai_feedback 表；新库/空卷无需执行）
docker compose exec -T mysql mysql -uroot -p123456 milktea_planet < sql/migrations/V2__ai_feedback.sql

# 知识库蓝绿入库 / 回滚（真实 Embedding；建议先评估再切流量）
docker compose exec -T python-ai python ingest.py --status
docker compose exec -T python-ai python ingest.py --version v2            # 构建 v2 并切 Alias
docker compose exec -T python-ai python ingest.py --switch v1             # 回滚到 v1
docker compose exec -T python-ai python evaluation/evaluate_retrieval.py --gate

# 可选观测栈（Prometheus :9090 / Grafana :3000，admin / admin123）
docker compose --profile observability up -d
# 查看指标
curl -s http://localhost:8080/actuator/prometheus | grep -E "milktea_ai_"
curl -s http://localhost:8000/metrics | grep -E "^ai_"

# P2 运维：故障演练 / k6 压测 / 旧集合清理
ai-service/.venv/Scripts/python.exe scripts/fault_drill.py
docker run --rm -i --add-host=host.docker.internal:host-gateway \
  -e BASE_URL=http://host.docker.internal -e AI_RATE_PER_MINUTE=1 -e AI_DURATION=12s \
  grafana/k6 run - < scripts/loadtest.js
docker compose exec -T python-ai python ingest.py --switch v1 --prune-old
```

### 仍未完成（后续可选）

- **P2 剩余**：OpenTelemetry/Jaeger 链路追踪与 Langfuse；Testcontainers 后端集成测试；Playwright 前端 E2E；外部 Rerank 服务接入与评估对比；语义缓存、Token 预算/模型路由；知识库管理后台（文档 CRUD/审核）；点踩样本标注后台/自动回流。
- Ragas 接入与更大规模 LLM-as-Judge（当前为轻量小样本脚本）；评估集继续扩充到 100+。
- K8s / HTTPS / 灰度发布；依赖/镜像扫描与备份恢复演练。
- AI 推荐接口仍是规则推荐（未接 LLM）；404 页/管理员后台/推荐页等前端页面未做。
