# CLAUDE.md — JavaLearn / 「奶茶星球 MilkTea Planet」

> 给新会话里的 Claude：先读本文件，再看 `notes/00-新手上路指南.md` 与 `milktea-planet/README.md`。
> 最后更新：2026-12-21。用户是中文学习者，项目入门阶段，回答用中文，先结论后细节，代码与原理并重。
>
> Git：`JavaLearn/` 已初始化为独立仓库（分支 `main`），已配置 `origin = https://github.com/wzy106/JavaMilktea.git` 并推送 `main`（跟踪 `origin/main`）；GitHub Actions `milktea-planet-ci #1` 已在提交 `8a71270` 上跑通（4 个 job 全绿，约 44s）。也**不要提交到上层家目录仓库 `wzyhome`**。主要提交：`06bf255` 基线（v0.6）、`e07f5f4` 模块七/附录 G 文档、`d77646e` P1/P2、`192ed0c` v0.7 核心、`182759c` v0.7.0 增补（安全/反馈/蓝绿/观测栈）、`60b6624` 评测集 60 条、`d5ef3d9` P0、`26783e8` P1、`86f8b9e` P2、`8a71270` CI 加固。`.env` 含用户填入的真实 OpenCode Go Key（已被 `.gitignore` 忽略）：**绝不要读取/打印/提交它**；访问 OpenCode API 需 `x-opencode-session` 头与明确 User-Agent，见 `llm_client.py`。

---

## 1. 这个目录里有什么

```text
C:\Users\wzyls\Desktop\JavaLearn\
├── CLAUDE.md                        # 本文件（项目上下文，新会话先读）
├── Javanode.md                      # 原始完整笔记（单文件，36 课 + 加餐 + 8 附录 + 结语，含模块七 + 附录 H；大小见文件）
├── notes/                           # 分层分册版笔记（与 Javanode.md 内容同步的拆分副本）
│   ├── README.md                    # 分册总目录（先看这个）
│   ├── 00-新手上路指南.md            # 零基础入门路线（玩起来 → 三条链路 → 选路线 → 动手）
│   ├── 00-项目总览与学习路线.md
│   ├── 01-模块一-Java基础与面向对象/ … 06-模块六-AI全栈进阶路线/
│   ├── 07-模块七-AI工程化实战/        # 第 27–36 课（第二册）：真 LLM 流式、向量库、混合检索/Rerank、评估、安全、工程化、Java AI 生态、Agent/MCP、观测成本、生产实战
│   └── 08-附录/                     # A 数据库脚本、B 依赖、C 配置对照、D 踩坑、E 面试、F 验收、G AI 工程化术语与上线清单、H v0.7 落地记录与 OpenCode Go 实测、结语
└── milktea-planet/                  # 可运行的全栈项目（v0.7.0 核心 + 2026-12-20 增补）
    ├── README.md                    # 架构、启动、已实现功能、简化项、构建与联调记录（改代码后要更新它）
    ├── .env.example / .gitignore
    ├── docker-compose.yml           # 默认 7 服务：mysql / redis / rabbitmq / qdrant / python-ai / java-backend / frontend；observability profile 可选 prometheus + grafana
    ├── sql/init.sql                 # 建库建表 + 种子数据（顶部有 SET NAMES utf8mb4;）；sql/migrations/V2__ai_feedback.sql 为已有库升级脚本
    ├── observability/               # Prometheus 抓取/告警规则 + Grafana 数据源/看板自动配置
    ├── backend/                     # Java 21 + Spring Boot 3.3.5 + MyBatis + Redis + RabbitMQ + Security/JWT + AOP + Resilience4j + Micrometer/Prometheus
    │   ├── pom.xml, mvnw, mvnw.cmd, .mvn/wrapper/…（Maven Wrapper 3.9.9）
    │   ├── Dockerfile               # 多阶段构建（JDK 打包 → JRE 运行，COPY 到 /app/app.jar）
    │   └── src/main/java/com/milktea/planet/…（73 个主源文件）+ src/test/…（23 个测试类 100 用例，2026-12-31 修复批次后）
    ├── ai-service/                  # Python FastAPI + RAG/向量/评估（含 .venv，本地已装依赖）
    │   ├── ai_service.py, knowledge_base.py, llm_client.py, vector_store.py, ingest.py（蓝绿 Alias）… requirements.txt, Dockerfile
    │   └── tests/（104 个 unittest，2026-12-31 修复批次后）、evaluation/（dataset 60 条、guardrail_cases 35 条、gate_thresholds.json、baselines/、reports/、脚本）
    ├── scripts/                     # verify.sh（快速验证）、eval.sh（mock/real 评估：护栏+检索+生成+流式+Judge）、loadtest.js（k6）、fault_drill.py（故障演练）
    │   └── 统一 Loop 入口：verify；eval --mock 约 28s；eval --real 并发 4 + 缓存后约 13s；fault_drill 约 11.5s
    ├── frontend/                    # Vue 3 + Vite 6 + Element Plus（按需引入）+ Pinia + Vue Router + Axios
    │   ├── src/api|stores|router|layouts|views|utils, vite.config.js, nginx.conf, Dockerfile
    │   └── package.json, package-lock.json, node_modules/（已安装）, dist/（已构建）
```

> 此前存在过的 `HelloWorld.java`、`mybatis-demo/`、`springboot-demo/` 已按用户要求删除，不要重建。
> `backend/target/`、`frontend/node_modules/`、`frontend/dist/`、`ai-service/.venv/` 是本地构建产物（已在 `.gitignore`）。

---

## 2. 项目做什么

奶茶店「在线点单 + 会员 + 支付后异步发券/积分 + AI 客服」全栈应用。

- **前端**（Vue 3，SPA）：登录/注册、菜单点单（搜索/分类/下单/模拟支付）、我的订单（支付/取消）、AI 客服（SSE 流式打字机 + 参考来源 + 降级提示 + 流式失败自动回退非流式 + 👍/👎 反馈）；Element Plus 按需引入；Axios 拦截器、Pinia、路由守卫。
- **Java 后端**（:8080）：
  - `POST /api/auth/register|login`、`POST /api/auth/logout`（登出把 jti 写入 Redis 黑名单 `milktea:jwt:blacklist:{jti}`，TTL=剩余有效期）；注册密码最短 8 位、BCrypt cost=12；登录失败 5 次锁定 15 分钟（`LoginAttemptService`，Lua 原子 INCR+条件 EXPIRE，达阈值后每次失败重置 15 分钟 TTL）
  - `GET /api/drinks`、`GET /api/drinks/{id}`（公开）；`POST /api/drinks`、`PATCH /api/drinks/{id}/stock`（仅 ADMIN）
  - `POST /api/orders`、`GET /api/orders/my`、`GET /api/orders/{id}`、`POST /api/orders/{id}/pay`、`POST /api/orders/{id}/cancel`（需登录，校验归属防 IDOR）
  - `POST /api/ai/recommend`、`POST /api/ai/chat`、`GET /api/ai/chat/stream`（SSE，兼容 `sessionId` 与 `session_id`）、`POST /api/ai/feedback`（👍/👎 反馈，幂等 upsert `ai_feedback`）
  - `@Scheduled` 每分钟取消 30 分钟未支付订单并回补库存；`@OperationLog` AOP 审计
  - 支付成功后事务内写 `outbox_message`（事务性 Outbox：`OrderPaidPublisher` → `OutboxService`），提交后经 `notifyExecutor` 异步立即投递 RabbitMQ Topic（`milktea.order.exchange`, routing key `order.paid`）；`OutboxService` 注册 publisher confirm/returns 回调，只有 broker ack 且未退回才标 `SENT`，nack/不可路由/超时（`outbox.confirm-timeout-ms` 默认 5s）按指数退避重试（最多 5 次后 FAILED）→ `CouponConsumer`/`PointsConsumer` 调用 `OrderPaidRewardService`（`@Transactional`：流水 `insertIgnore` + 加分同事务 / 发券 `insertIgnore`），手动 ACK、DB 唯一索引幂等、异常 `nack requeue=true`（已移除无消费者的 `milktea.print.queue` 及绑定；Redis 不再作为消费去重关键路径）
  - 定时任务分布式锁：`SchedulerLockService`（Redis SET NX EX + Lua 比对释放，Redis 故障 fail-open），`OrderTimeoutTask`/`OutboxRelayTask` 已接入，多实例防重
  - 菜单详情 Redis Cache-Aside（空值防穿透、TTL 随机化；Redis 异常自动回退 DB）
  - 可观测：Actuator health + `/actuator/prometheus`（Micrometer 自定义 `milktea_ai_chat_requests_total{mode,result}`、`milktea_ai_feedback_total{rating}`）
- **Python AI 服务（v0.7.0，:8000）**：
  - `GET /health`（含 `llm_enabled`、`kb_version`）、`GET /metrics`（Prometheus 指标：请求/延迟/降级/缓存/护栏/Token/成本 + P2 阶段指标 `ai_ttft_seconds`、`ai_retrieval_duration_seconds`、`ai_llm_duration_seconds`）、`POST /api/ai/recommend`（仍为规则推荐，未接 LLM）
  - `POST /api/rag/chat`、`POST /api/rag/chat/stream`（SSE）：安全护栏 → 会话历史 → 缓存 → 混合检索（qwen3-embedding-8b + Qdrant + 纯 Python BM25 → RRF → 可选 Rerank）→ Prompt(版本化) → OpenCode Go `deepseek-v4.1-flash` 真模型（流式/非流式）→ 输出清理/引用校验 → Redis 会话/缓存；流式解析 usage chunk、无 usage 时字符近似估算并打 `ai_llm_usage_estimated_total`。
  - 蓝绿知识更新：`ingest.py --version v2 [--no-switch]` 写入物理集合 `milktea_kb_v{N}` → 校验 → 原子切换 Alias `milktea_kb_current`；`--switch v1` 回滚；`--prune-old` 清理旧版本物理集合（保留当前目标）；`--status` 查看。运行时 `active_kb_version()` 优先取 Alias 目标（30s 缓存）作为缓存版本（`kb_version` 字段显示如 `milktea_kb_v1`），Alias 不可用时回退 `KB_VERSION`。
  - 检索阈值：`VECTOR_MIN_SCORE=0.40`、`BM25_MIN_SCORE=2.0`（按 36 条子集校准，扩到 60 条后仍通过）；BM25 命中分低于阈值会被过滤。
  - 关键文件：`llm_client.py`（流式严格校验 `[DONE]`/error chunk/`finish_reason`）、`prompts.py`、`embeddings.py`、`chunking.py`、`vector_store.py`、`ingest.py`（禁止物理名==Alias、`--prune-old` 需 `--yes` 且仅匹配 `<prefix>vN`、按本次写入数校验、伪向量模式禁切 Alias）、`bm25_index.py`、`fusion.py`、`query_rewrite.py`、`rerank.py`、`context_builder.py`、`retrieval.py`、`guardrails.py`（含 `sanitize_stream_delta`）、`session_store.py`/`cache.py`/`rate_limit.py`（Redis 指数退避重连 + 内存兜底 TTL/容量上限）、`telemetry.py`、`trace.py`（TraceId contextvar/日志前缀/X-Trace-Id 中间件）、`evaluation/`（dataset 60 条、guardrail_cases 35 条、`evaluate_generation.py` 多轮回放+仅 ok 样本计质量指标、`evaluate_guardrails.py`、`evaluate_streaming.py`、`evaluate_judge.py`、`export_bad_cases.py`、`baseline.py`、`gate_config.py`、`gate_thresholds.json`、`report_summary.py`、`embedding_cache.py`、`baselines/`）、`tests/`（104 个 unittest）。
  - P1 评估资产：`evaluation/reports/` 含 retrieval/generation/guardrail/streaming/judge 报告与 `.summary.json/.md`；`baselines/` 有 retrieval/generation/guardrail 基线；`export_bad_cases.py` 导出坏例候选到 `evaluation/candidates/`（已忽略，待人工标注）。
  - 未配置 LLM Key 或调用失败 → mock 模板 + `degraded=true`；向量失败 → BM25 → 旧关键词；Rerank 未配置自动跳过。
- **OpenCode Go 接入（已生效）**：`.env`（已 gitignore，不提交/不打印）配置 `LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`、`LLM_MODEL=deepseek-v4.1-flash`、`LLM_SESSION_HEADER=x-opencode-session`、`LLM_USER_AGENT=milktea-planet-ai/0.7.0`、`LLM_STREAM_INCLUDE_USAGE=false`；Embedding：`qwen3-embedding-8b`、dimension 1024、`EMBEDDING_SEND_DIMENSIONS=true`（Key 留空自动复用 `LLM_API_KEY`）；LLM-as-Judge 独立评审：`JUDGE_MODEL=glm-5.3`（默认，与生成模型解耦）、`JUDGE_BASE_URL`/`JUDGE_API_KEY` 留空复用 `LLM_*`、`JUDGE_TEMPERATURE=0`、`JUDGE_MAX_TOKENS=800`；阈值/限流/`KB_VERSION`/`KB_VERSION_CACHE_TTL_SECONDS`/`BM25_MIN_SCORE` 等见 `.env`。文档：<https://opencode.ai/docs/console/go/>、模型元数据 <https://opencode.ai/zen/go/v1/models>。套餐定位 coding-agent 流量有额度/滥用监控，勿用于高并发业务。实测 OpenCode Go 流式即使不发 `stream_options` 也会返回 usage chunk，`llm_client.stream_chat` 已解析。
- **Java 网关 v0.7 增强**：`AiChatRequest.sessionId` 透传；`AiResilienceService` + `Resilience4j`（`@CircuitBreaker/@Retry`，非流式，fallback 返回降级回答；4xx 转 `BusinessException` 不重试不熔断，返回 HTTP 400）；SSE `RagStreamClient` 透传 `X-Trace-Id` 与 `session_id`，收到 done 时写 `chat_history` 并注入 `historyId`；RestTemplate 超时 35s；`/api/ai/chat*` 限流用 Lua 原子 `INCR+EXPIRE`。
- **模块七 + 附录 H（2026-12-19，2026-12-20 增补）**：AI 工程化实战 10 课 + 附录 G/H；`milktea-planet` 已落地 v0.7 核心 + 增补并经真实 OpenCode Go + Qdrant + 全栈 Docker 联调通过，详见 `milktea-planet/README.md` 与 `notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。
- **鉴权**：Spring Security 6 `SecurityFilterChain`；`JwtAuthenticationFilter` 解析 `Authorization: Bearer <jwt>` 并查 `TokenBlacklistService`（jti 黑名单）；权限名 `ROLE_<JWT角色>`（`hasRole("ADMIN")`）；`@AuthenticationPrincipal Long memberId` 取当前会员。
  - 安全配置要点：CSRF 关闭、无状态 Session、CORS 允许 `localhost:*`、`DispatcherType.ASYNC/ERROR` permitAll（SSE 异步派发需要）；`/actuator/health|info|prometheus` permitAll（生产应把 prometheus 收口到内网/管理端口）。
- **默认账号**（密码 `123456`，BCrypt 哈希已写入 `sql/init.sql`）：
  - `13800000001` 小甜（MEMBER）
  - `13800000002` 店长（ADMIN）
- **访问地址**：前端 http://localhost ，后端 :8080（`/actuator/health`、`/actuator/prometheus`），AI 文档 http://localhost:8000/docs ，RabbitMQ 管理后台 http://localhost:15672（`admin` / `admin123`），可选观测栈 Prometheus :9090 / Grafana :3000（admin/admin123，`--profile observability`）。

---

## 3. 环境与构建命令

已确认的本地环境：Windows 11 + Git Bash；Java 21（Temurin）；**`mvn` 不在 PATH**；Node 24 / npm 11；Python 3.14；Docker Desktop + Compose v5（daemon 可用，但**服务当前可能没在运行，先 `docker compose ps` 确认**）。

```bash
cd C:/Users/wzyls/Desktop/JavaLearn/milktea-planet

# 基础设施/全部容器（需先打开 Docker Desktop）
docker compose up -d --build          # 镜像若已构建，后续用 up -d 即可
docker compose ps
docker compose logs -f java-backend

# 后端（Maven Wrapper 自带 Maven 3.9.9；Git Bash 用 ./mvnw，Windows cmd 用 mvnw.cmd）
cd backend && ./mvnw clean package    # 产出 target/milktea-planet-backend-0.7.0.jar
# 若需直接调用 Maven：C:/Users/wzyls/.m2/tools/apache-maven-3.9.9/bin/mvn

# 前端
cd frontend && npm run build          # 产出 dist/；开发 npm run dev（:5173，代理 /api -> :8080）

# Python（ai-service/.venv 已创建并装好依赖）
cd ai-service && python -m py_compile ai_service.py knowledge_base.py
# 或 ./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

- 后端测试（2026-12-31 修复批次实跑）：`./mvnw test` → **23 个测试类 100 个用例全部通过**（`Tests run: 100, Failures: 0, Errors: 0, Skipped: 0`）；Python 单元测试 **104 个通过**（`cd ai-service && ./.venv/Scripts/python.exe -m unittest discover -s tests`，`Ran 104 tests in 68.4s OK`）；前端 `npm run build` 通过。旧口径（2026-12-20）：Java 48、Python 69。
- 统一脚本：`./scripts/verify.sh`（编译/单测/前端构建/Compose 校验）；`./scripts/eval.sh --mock`（护栏+检索+生成+流式离线评估，约 28s）；`./scripts/eval.sh --real [--retrieval-only|--generation-only|--streaming-only|--guardrails-only] [--judge] [--compare-model MODEL] [--no-baseline] [--concurrency N] [--stream-limit N] [--judge-limit N]`（容器内真实评估+基线对比；60 条检索首次并发 4 约 1 分钟，缓存后约 13s）。
- P2 运维脚本：`scripts/fault_drill.py`（停/恢复 python-ai 验证降级与恢复，约 11.5s）；`scripts/loadtest.js`（k6 browse + ai_chat，可短压测）；`ingest.py --switch <v> --prune-old`（清理旧物理集合）。
- 评估专项命令：`evaluate_guardrails.py --gate`（35 条确定性护栏用例）；`evaluate_streaming.py --gate --limit 4`（TTFT）；`evaluate_judge.py --gate --limit 5 [--judge-model glm-5.3] [--compare-model kimi-k3]`（LLM-as-Judge 小样本，默认评审模型由 `JUDGE_MODEL` 控制，消耗真实 LLM）；`export_bad_cases.py [--all]`（导出点踩/降级/未命中坏例候选，需 MySQL 容器）。
- TraceId 验证：Java `TraceIdFilter` 生成/沿用 `X-Trace-Id` 并写 MDC（日志 `[traceId]`），`AsyncConfig` TaskDecorator 传递到流式线程；Python `trace.py` 中间件设置 contextvar 并回写响应头，日志 `[trace=...]`，LLM 请求透传；Java/Python 均已实测日志关联。
- 前端构建：Vite 6 成功；Element Plus 由 `unplugin-auto-import` + `unplugin-vue-components` 按需引入，主 chunk 约 129KB（曾 >1MB）。
- 本地 Python：`ai-service/.venv/Scripts/python.exe`（依赖含 jieba、redis、prometheus-client；Docker 镜像用清华 PyPI 镜像构建）。
- 评估命令：`docker compose exec -T python-ai python evaluation/evaluate_retrieval.py --gate`（容器内已有 Qdrant/Embedding 环境；当前 60 条）、`evaluation/evaluate_generation.py --limit 60`（需要服务与 LLM Key，含 4 条多轮回放；耗时较长）；报告在 `ai-service/evaluation/reports/`。
- 蓝绿入库/回滚：`docker compose exec -T python-ai python ingest.py --status|--version v2|--switch v1`。
- 已有库升级：`docker compose exec -T mysql mysql -uroot -p123456 milktea_planet < sql/migrations/V2__ai_feedback.sql`。
- 可选观测栈：`docker compose --profile observability up -d`（Prometheus :9090、Grafana :3000），`docker compose stop prometheus grafana` 关闭。

---

## 4. 已完成的验证（2026-12-19，Docker 全栈联调通过）

- 6 容器全部 healthy/up；`/` 返回 SPA、`/actuator/health` = `{"status":"UP"}`。
- Nginx `/api` 反代 → 登录种子会员 200 返回 JWT；无 Token `/api/orders/my` 401；MEMBER 调 `POST /api/drinks` 403。
- 下单 100→98 库存、总价 3100 分；模拟支付后订单 `PAID`，CouponConsumer 发券（500 分）、PointsConsumer 加积分（+31）并写流水。
- 下单后取消：订单 `CANCELLED`，库存回补。
- AI 推荐返回「生椰拿铁」；RAG 命中带来源、无关问题 `hit=false`；SSE 经 Nginx→Java `SseEmitter`→Python `StreamingResponse` 逐块到达（21 个 delta + done）。
- 管理员新增饮品/改库存、参数校验 400、注册新会员均通过。
- **联调后已重新导入 `sql/init.sql` 并 `FLUSHDB` Redis**：数据库处于初始干净状态（饮品 波霸奶茶 1550/100、满杯柠檬茶 1200/80、生椰拿铁 1800/60；2 个种子账号；无订单/聊天记录）。

### v0.7 实测（2026-12-19，真实 OpenCode Go + Qdrant + 7 容器）

- **OpenCode Go**：`/health` `llm_enabled=true`；非流式真实 RAG 回答带 `[1]` 引用、`degraded=false`；流式经 Nginx→Java `SseEmitter`→Python 首 delta ~2.3s；Embedding `qwen3-embedding-8b` 1024 维入库 6 篇真实向量。
- **检索评估**（15 条）：Hit/Recall/MRR/NDCG@3 = 1.000；拒答召回 1.000、误拒答 0；`[GATE PASS]`。
- **生成评估**（15 条）：errors=0、refusal_accuracy=1.000、有回答题引用率 13/13（总体 citation_rate 0.867）、平均关键词覆盖 0.817、degraded 0、平均 5.14s。
- **缓存**：同问题第二次（新会话）5.01s → 0.05s；**多轮**：同 sessionId 追问"那优惠券呢？"结合上下文正确回答；**护栏**：注入问题经 Java 返回 HTTP 400 统一 Result。
- **容错**：停 `python-ai` 后 Java `/api/ai/chat` 2.39s 返回 HTTP 200 `degraded=true` 友好提示；重启后恢复。
- 全栈 7 容器（mysql/redis/rabbitmq/qdrant/ai/java/frontend）healthy/up；`/metrics` 暴露全部核心指标；`.github/workflows/ci.yml` 已在 GitHub Actions 跑通（提交 `8a71270`，run #1，约 44s，4 个 job 全绿）。
- 详细记录与剩余项见 `notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。

### v0.7.0 增补实测（2026-12-20，真实 OpenCode Go + Qdrant + 7 容器，另验证可选观测栈）

- 单元测试（2026-12-20 旧口径，历史记录）：Python **69/69**、Java **48/48**（12 个测试类）；后端 `mvn package`、前端 `npm run build`、`docker compose config -q` 通过。**2026-12-31 修复批次后**：Python 104/104、Java 100/100（23 个测试类）、前端构建与 `docker compose config -q` 通过（详见 `milktea-planet/README.md` 文末「2026-12-31 可靠性 / 安全修复批次」）。
- P2 可靠性/运维：事务性 Outbox（支付事务写 outbox + 异步立即投递 + 5s 中继 + 指数退避/最大 5 次）；停 RabbitMQ 演练：支付 0.03s 返回，outbox PENDING → RabbitMQ 恢复后自动补发 SENT（retry=2），券/积分正常；Redis 分布式锁接入定时任务；阶段指标 `ai_ttft_seconds`/`ai_retrieval_duration_seconds`/`ai_llm_duration_seconds` 实测有值；Grafana 14 面板、Prometheus 8 规则加载成功；`fault_drill.py` 通过（非流式降级 2.05s、SSE error、重启恢复约 11.5s）；k6 短压测 106 请求 0 失败；`--prune-old` 实测清理 `milktea_kb_oldtest`；测试后 DB 重新导入 init.sql、Redis FLUSHDB。
- P1 Loop 工程：门禁阈值配置化 `gate_thresholds.json` + 报告 `.summary.json/.md` 输出；护栏评估 35/35（注入拦截 1.0、正常误杀 0、PII/输出/引用 1.0）；真实流式 4 条 `done_rate=1.0、avg_ttft=3.284s、p95=7.71s、avg_total=3.485s、errors=0`；LLM-as-Judge 独立评审真实 3 条：主评审 `glm-5.3` `avg_faithfulness=4.667、relevance=5.0、clarity=5.0`，对比评审 `kimi-k3` `4.0/5.0/5.0`，9 对分数一致率 0.889、平均分差 0.222（faithfulness 一致率 0.667，q001 4 vs 2）；`export_bad_cases.py` 测试导出（点踩+降级）与去重通过；TraceId 在 Python 直连/Java 非流式/SSE 流式日志与响应头贯通；`alerts.yml` 8 条规则 `promtool check rules` 成功；`observability/SLO.md` 已添加；`eval.sh --mock` 扩展护栏+流式后约 28s 全部通过。
- P0 Loop 工程：`scripts/verify.sh` 通过（约 88s）；`scripts/eval.sh --mock` 通过（约 24s，mock 检索 Hit=0.9434/拒答召回 1.0，mock 生成拒答准确率 0.95/引用率 0.833）；`scripts/eval.sh --real --retrieval-only` 通过（并发 4 + Embedding 缓存：首次约 24s、缓存命中约 13s；基线对比 `baseline=OK`）；基线回退/样本数不一致门禁与缓存单测通过；CI workflow 已加 Qdrant service + mock eval 步骤，并已在 GitHub Actions 实跑通过（提交 `8a71270`，run #1，约 44s）。
- 登录锁定：连续 5 次错误密码 401，第 6 次 429，清理 Redis 计数后恢复 401；登出黑名单：登出后旧 Token 调 `/api/orders/my` 401，另一有效 Token 200。
- 非流式：首次 4.53s `hit=true degraded=false historyId=1`；重复问题 0.03s 缓存命中；流式：`sessionId` 写入 Python 会话（LLEN=4），追问「那优惠券呢？」正确回答 24 小时返还；done 带 `historyId` 并落 `chat_history`；旧参数 `session_id` 兼容。
- 反馈：`POST /api/ai/feedback` 创建 200 → 改评 -1（comment 持久化）→ rating=2 400 → 他人记录 403 → 不存在 404；`ai_feedback` 表迁移已执行。
- 蓝绿：`ingest.py --version v1` 真实 Embedding 入库 `milktea_kb_v1`（6 chunk）并自动迁移旧同名物理集合；`--version v2 --no-switch` → `--switch v2` → `--switch v1` 回滚通过；`--status` 显示 Alias `milktea_kb_current → milktea_kb_v1`。
- 检索评估（2026-12-20 扩至 60 条）：`Hit/Recall@3=1.000`、`MRR@3=0.9906`、`NDCG@3=0.993`、`abstain_recall=1.000`（7/7）、`false_abstain_rate=0.000`、`[GATE PASS]`；过程中 1 次向量检索异常自动降级 BM25；响应 `kb_version` 为 `milktea_kb_v1`（Alias 联动）。
- 生成评估（2026-12-20 扩至 60 条，含 4 条多轮回放，真实 `deepseek-v4.1-flash`）：`errors=0`、`refusal_accuracy=1.000`（7/7）、`citation_rate=0.883`（53/53 有回答题带引用，7 条拒答无引用）、`avg_keyword_coverage=0.825`、`degraded_rate=0.000`、`avg_latency_s=2.68`、`[GATE PASS]`；报告 `evaluation/reports/generation_eval.json`。
- 流式 usage：日志 `[LLM] stream ... usage=744（来自网关 usage）`；`/metrics` 的 `ai_tokens_total`、`ai_llm_cost_cents_total` 累加。无 usage 时估算路径有单测。
- 容错：停 `python-ai` → 非流式 200 + `degraded=true`（5.06s）落库，流式返回 `type=error`；重启后 healthy。
- 观测栈：`--profile observability up -d` 后 Prometheus 三个 target 全部 up，`ai_requests_total`、`ai_tokens_total`、`milktea_ai_chat_requests_total` 有数据；Grafana 11.4.0 自动加载数据源与 `milktea-overview` 看板；验证后已 `docker compose stop prometheus grafana`。
- 清理：测试产生的 `chat_history`/`ai_feedback` 已清空、Redis `FLUSHDB`；Qdrant 保留 Alias `milktea_kb_current → milktea_kb_v1`（6 points）。

### 联调时修过并已同步到笔记的问题（别再踩）

1. **`backend/Dockerfile`**：`COPY ... /app/app.jar` 必须配 `RUN chown app:app /app/app.jar`（曾经误写 `/app.jar` 导致镜像构建失败）。已同步 `Javanode.md` 与 `notes/05-…/24-第24课-Docker与Compose部署.md`。
2. **`sql/init.sql` 必须第一行 `SET NAMES utf8mb4;`**，否则 MySQL 官方镜像初始化脚本时按 latin1 解析导致中文双写编码乱码（`æ³¢éœ¸å¥¶èŒ¶`）。已同步笔记第 13 课与附录 A。
3. Spring Boot 3.3.5 的 `RestTemplateBuilder` 用 `setConnectTimeout(Duration)` / `setReadTimeout(Duration)`（不是 Boot 3.4+ 的 `connectTimeout/readTimeout`）。
4. `pom.xml` 加了 `org.apache.commons:commons-pool2`（`application.yml` 配置了 Lettuce 连接池）。
5. SSE 场景 `SecurityConfig` 中 `dispatcherTypeMatchers(DispatcherType.ASYNC, DispatcherType.ERROR).permitAll()`，避免 `SseEmitter` 异步派发被重复拦截。
6. 启动日志里的 `Using generated security password` 是 Spring Security 自动配置的默认用户，不影响自定义 JWT 链路（可按需提供 `UserDetailsService` 或排除自动配置来消除）。

---

## 5. 关键文件索引（改代码先看这里）

| 主题 | 文件（`milktea-planet/` 下） |
| :--- | :--- |
| 启动类/扫描 | `backend/src/main/java/com/milktea/planet/MilkTeaPlanetApplication.java`（`@MapperScan` + `@ConfigurationPropertiesScan` + `@EnableScheduling/@EnableAsync`） |
| 统一响应/错误码/全局异常 | `backend/.../common/Result.java`, `ErrorCode.java`, `GlobalExceptionHandler.java` |
| 实体 | `backend/.../entity/{Member,Drink,Order,OrderItem,ChatHistory,OutboxMessage}.java` |
| DTO（含校验注解） | `backend/.../dto/*.java`（记录类；`AiRecommendResponse` 的 `priceCents` 序列化为 `price_cents`） |
| Mapper 接口 + XML | `backend/.../mapper/*.java` + `backend/src/main/resources/mapper/*.xml` |
| 登录/注册/登出 | `AuthController` → `AuthServiceImpl` → `MemberMapper`；`security/JwtUtils`, `JwtAuthenticationFilter`, `TokenBlacklistService`, `service/LoginAttemptService`, `config/SecurityConfig` |
| 饮品/缓存 | `DrinkController` → `DrinkServiceImpl`（Redis Cache-Aside，key `milktea:drink:{id}`） |
| 订单事务/MQ | `OrderController` → `OrderServiceImpl` → `OrderMapper.xml`；`mq/OrderPaidPublisher`, `CouponConsumer`, `PointsConsumer` |
| RabbitMQ 声明 | `config/RabbitConfig.java`（队列/交换机/死信/`Jackson2JsonMessageConverter`） |
| 定时取消 | `task/OrderTimeoutTask.java` → `OrderService.cancelTimeoutOrders(30)`（已接入 `SchedulerLockService`） |
| 支付事件可靠性 | `mq/OrderPaidPublisher.java`、`service/OutboxService.java`、`mapper/OutboxMapper.java` + XML、`task/OutboxRelayTask.java`、`entity/OutboxMessage.java`（事务性 Outbox + 异步立即投递 + 5s 中继补偿 + 指数退避） |
| 定时任务锁 | `service/SchedulerLockService.java`（Redis SET NX EX + Lua 比对释放，fail-open，ShedLock 风格）；`task/OrderTimeoutTask.java`、`task/OutboxRelayTask.java` |
| AI 网关 | `client/AiServiceClient.java`（RestTemplate，超时/降级）、`client/RagStreamClient.java`（JDK HttpClient 读 SSE 并转发 `SseEmitter`，done 时写历史并注入 historyId）、`controller/AiChatController.java`（Lua 限流 10 次/分钟、`/api/ai/feedback`） |
| AI 历史与反馈 | `service/ChatHistoryService.java`、`service/FeedbackService.java`、`mapper/{ChatHistory,Feedback}Mapper` + XML；表 `chat_history`、`ai_feedback`（迁移 `sql/migrations/V2__ai_feedback.sql`） |
| 可观测指标 | `metrics/AiMetrics.java`、`ai-service/telemetry.py`（含 `ai_ttft_seconds`/`ai_retrieval_duration_seconds`/`ai_llm_duration_seconds`）、`observability/SLO.md`、`observability/prometheus/alerts.yml`（8 条）、`observability/grafana/dashboards/milktea-overview.json`（14 面板） |
| 运维演练 | `scripts/fault_drill.py`（停/恢复 python-ai 降级演练）、`scripts/loadtest.js`（k6）、`ingest.py --prune-old` |
| 线程池 | `config/AsyncConfig.java`（`notifyExecutor`、`streamingExecutor`） |
| AOP 审计 | `annotation/OperationLog.java`、`aspect/OperationLogAspect.java` |
| Python AI | `ai-service/ai_service.py`（接口/模型/生成/RAG/流式/`active_kb_version`）、`ai-service/knowledge_base.py`（6 条知识 + 旧检索兜底）、`ai-service/retrieval.py`（混合检索 + 阈值） |
| Python 入库/向量 | `ai-service/ingest.py`（蓝绿 Alias CLI）、`vector_store.py`（Alias/集合管理）、`embeddings.py`、`chunking.py` |
| 前端入口 | `frontend/src/main.js`, `App.vue`（ElConfigProvider）, `router/index.js`（登录守卫）, `stores/auth.js`, `api/http.js`（Axios 拦截器）, `api/ai.js`（`askAi`、`askAiStream`、`submitFeedback`）；`vite.config.js`（Element Plus 按需引入） |
| 前端页面 | `frontend/src/views/{LoginView,DrinkListView,OrderListView,AiChatView}.vue`（反馈按钮/流式回退）、`layouts/MemberLayout.vue` |
| 部署 | `docker-compose.yml`（7 服务 + `observability` profile）、`frontend/nginx.conf`（SPA 回退 + `/api` 反代 + `proxy_buffering off`）、各模块 `Dockerfile` |

### AI 服务配置速查

- Java 端通过 `AI_SERVICE_BASE_URL`（本地默认 `http://localhost:8000`，Compose 为 `http://python-ai:8000`）调 Python。
- 接入真实大模型：在 `milktea-planet/.env` 配 `LLM_BASE_URL`（OpenAI 兼容 `/v1` 地址）、`LLM_API_KEY`、`LLM_MODEL`，然后 `docker compose up -d python-ai` 重建容器（环境变量启动时读取）。推荐接口目前仍是规则推荐，未接 LLM。
- Compose 环境变量覆盖 Spring 配置：`SPRING_DATASOURCE_URL` 等，完整列表见 `docker-compose.yml` 与笔记附录 C。

---

## 6. 已知简化 / 可继续完善（除非用户要求，不要擅自大改）

- 测试（2026-12-31 修复批次后）：Java 23 个测试类 100 用例（含 MQ 事务幂等/requeue、Outbox confirm/return、超时取消独立事务、库存缓存提交后失效、AiChatController SSE 400/429/503、LoginAttemptService Lua、RagStreamClient/AsyncConfig、ChatHistory 字节截断、BCrypt/启动告警等）；无 Controller/Service 集成测试/Testcontainers；Python 104 个单测（含流式严格校验、Redis 退避重连、ingest 安全、评估口径、recommend 白名单）。CI workflow 已钉 action SHA 并加非阻塞 npm audit/pip-audit；旧 GitHub Actions `milktea-planet-ci #1` `8a71270` 通过记录保留。
- P0/P1/P2 已落地（部分）：`scripts/verify.sh`、`scripts/eval.sh`（mock/real 护栏+检索+生成+流式+Judge）、评估并发与 Embedding 缓存、基线回退门禁、`gate_thresholds.json` + 摘要、`export_bad_cases.py`、`evaluate_guardrails/streaming/judge.py`、`TraceIdFilter`/`trace.py`、`observability/SLO.md` + 8 条告警 + 14 面板、事务性 Outbox + 中继补偿、Redis 定时任务分布式锁（ShedLock 风格）、阶段指标 TTFT/检索/LLM、`fault_drill.py`、k6 `loadtest.js`、`ingest.py --prune-old`。
- 后续 P2/P3 剩余：OpenTelemetry/Jaeger 与 Langfuse、Testcontainers 后端集成测试、Playwright 前端 E2E、外部 Rerank 接入与评估对比、语义缓存/Token 预算/模型路由、知识库管理后台、点踩标注后台/自动回流、K8s/HTTPS/灰度、依赖/镜像扫描与备份演练。
- 安全：登出黑名单与登录失败锁定已实现（Redis 不可用时 fail-open）；2026-12-31 批次已做最小加固：Compose 宿主机端口仅绑 `127.0.0.1`、Redis 启用 `requirepass`（`REDIS_PASSWORD`，`.env.example` 有说明，后端 `SPRING_DATA_REDIS_PASSWORD`/Python `REDIS_URL` 同步）、RabbitMQ 账号可用 env 覆盖、默认 JWT/DB/Redis/RabbitMQ 凭据启动打印 `【安全告警】`、BCrypt cost=12、注册密码最短 8 位、Nginx 全 location 安全头 + CSP + 仅 HTTPS HSTS。仍有：默认开发凭据保留以保证本地一键启动（生产需改 `.env`）、`python-ai` 无服务间鉴权（靠 127.0.0.1 绑定缩小暴露面）、登录按 IP 限流未做；生产 HTTPS/密钥管理（Vault/KMS）、`/actuator/prometheus` 内网收口、上传边界测试未做。
- AI 推荐接口仍是规则推荐（未接 LLM）；`chat_history` 不记录 `session_id`/缓存命中；`/api/ai/chat/stream` 已加前端非流式回退；支付事件已改用事务性 Outbox（失败由 `OutboxRelayTask` 补偿，不再仅依赖 catch 日志）。
- AI 工程剩余：外部 Rerank 服务未接入（代码就绪，配置 `RERANK_URL` 即启用）；Ragas 未接入（已有独立模型 LLM-as-Judge 小样本 + 双评审对比 `evaluation/evaluate_judge.py`，评估集 60 条含 4 条多轮）；OpenTelemetry/Jaeger 链路追踪与 Langfuse 未接入；观测栈仅 Prometheus/Grafana（`observability` profile 验证后已停止）；坏例候选可用 `export_bad_cases.py` 导出，但人工标注/合并进 dataset 仍手工；蓝绿旧集合可用 `ingest.py --prune-old` 手动清理。后端/前端/Python 版本号仍为 0.7.0。
- 前端：无管理员后台页、无 AI 推荐展示页、无 404 页；Element Plus 已按需引入。
- 业务：一次订单只能下一种饮品×数量，无购物车多商品；优惠券/积分表与消费者已通但下单未使用券/积分；订单状态无 `MAKING/DONE` 流转接口、无退款（定时任务已用 `SchedulerLockService` 防重）。

---

## 7. 协作约定（用户偏好）

- 用中文回答；用户是项目初学者，需要「结论先行 + 通俗解释 + 可操作步骤」，同时保持技术准确。
- **改完项目代码要同步更新 `milktea-planet/README.md`**（架构/文件职责/已实现项/构建与验证记录）。
- **笔记有两份**：`Javanode.md`（原始完整版）与 `notes/`（分层分册版）。若修正的是"来自笔记的错误/知识点"，尽量两边同步；改索引时保持 `notes/` 内相对链接有效（已完成链接校验）。`Javanode.md` 置顶和 `notes/README.md` 都指向 `notes/00-新手上路指南.md`。
- 用户可能要求删除文件或调整目录；此类操作先确认范围（之前已明确删掉 HelloWorld.java / mybatis-demo / springboot-demo 三个演示项）。
- 不要主动 git commit/push（除非用户要求）。
- Windows/Git Bash 注意：
  - 用 `curl -d '中文'` 可能被 Windows curl 按 GBK 编码导致后端报 `Invalid UTF-8 start byte`；测试中文请求用 Python `urllib`（UTF-8 编码）或把 JSON 写入 UTF-8 文件后 `--data-binary @file`。
  - Git Bash 的 `/tmp` 路径不能直接传给原生 Windows Python；用项目相对路径。
  - 修改 `sql/init.sql` 后重新初始化：`docker compose exec -T mysql mysql -uroot -p123456 -e "DROP DATABASE IF EXISTS milktea_planet;"` 再 `docker compose exec -T mysql mysql -uroot -p123456 < sql/init.sql`，并清 Redis 相关 key（注意：不要在服务运行高峰时做，重启/重连即可恢复）。
- 查看运行状态/排错首选：`docker compose ps` → `docker compose logs --tail 80 <service>`；MySQL 连接 `localhost:3306` root/123456 库 `milktea_planet`。

---

## 8. 快速自检（新会话接手时）

```bash
cd C:/Users/wzyls/Desktop/JavaLearn/milktea-planet
docker compose ps
# 若未启动：打开 Docker Desktop 后 docker compose up -d
curl -s http://localhost:8080/actuator/health
curl -s -X POST http://localhost/api/auth/login -H "Content-Type: application/json" \
  -d '{"phone":"13800000001","password":"123456"}'
```

登录返回的 `data.token` 为 JWT（HS384，因为默认 secret 长度 ≥ 48 字节）；后续请求带 `Authorization: Bearer <token>`。默认 JWT secret/Redis 密码等仅用于本地演示，启动日志出现 `【安全告警】` 时请按 `.env.example` 覆盖为强随机值。
