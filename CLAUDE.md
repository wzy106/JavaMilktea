# CLAUDE.md — JavaLearn / 「奶茶星球 MilkTea Planet」

> 给新会话里的 Claude：先读本文件，再看 `notes/00-新手上路指南.md` 与 `milktea-planet/README.md`。
> 最后更新：2026-12-19。用户是中文学习者，项目入门阶段，回答用中文，先结论后细节，代码与原理并重。
>
> Git：`JavaLearn/` 已初始化为独立仓库（分支 `main`，未配置 remote，不提交到 GitHub；也**不要提交到上层家目录仓库 `wzyhome`**）。已有提交：`06bf255` 基线（v0.6）、`e07f5f4` 模块七/附录 G 文档、`d77646e` P1/P2；以及本次 v0.7 核心（P1–P7 完整实现 + OpenCode Go 接入 + 评估 + 附录 H 等）提交。`.env` 含用户填入的真实 OpenCode Go Key（已被 `.gitignore` 忽略）：**绝不要读取/打印/提交它**；访问 OpenCode API 需 `x-opencode-session` 头与明确 User-Agent，见 `llm_client.py`。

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
└── milktea-planet/                  # 可运行的全栈项目（按笔记搭建，v0.6）
    ├── README.md                    # 架构、启动、已实现功能、简化项、构建与联调记录（改代码后要更新它）
    ├── .env.example / .gitignore
    ├── docker-compose.yml           # 6 服务：mysql / redis / rabbitmq / python-ai / java-backend / frontend
    ├── sql/init.sql                 # 建库建表 + 种子数据（顶部有 SET NAMES utf8mb4;）
    ├── backend/                     # Java 21 + Spring Boot 3.3.5 + MyBatis + Redis + RabbitMQ + Security/JWT + AOP + Resilience4j
    │   ├── pom.xml, mvnw, mvnw.cmd, .mvn/wrapper/…（Maven Wrapper 3.9.9）
    │   ├── Dockerfile               # 多阶段构建（JDK 打包 → JRE 运行，COPY 到 /app/app.jar）
    │   └── src/main/java/com/milktea/planet/…（57 个主源文件）+ src/test/…（JwtUtilsTest 3 用例）
    ├── ai-service/                  # Python FastAPI + 知识库检索（含 .venv，本地已装依赖）
    │   ├── ai_service.py, knowledge_base.py, requirements.txt, Dockerfile
    ├── frontend/                    # Vue 3 + Vite 6 + Element Plus + Pinia + Vue Router + Axios
    │   ├── src/api|stores|router|layouts|views|utils, vite.config.js, nginx.conf, Dockerfile
    │   └── package.json, package-lock.json, node_modules/（已安装）, dist/（已构建）
```

> 此前存在过的 `HelloWorld.java`、`mybatis-demo/`、`springboot-demo/` 已按用户要求删除，不要重建。
> `backend/target/`、`frontend/node_modules/`、`frontend/dist/`、`ai-service/.venv/` 是本地构建产物（已在 `.gitignore`）。

---

## 2. 项目做什么

奶茶店「在线点单 + 会员 + 支付后异步发券/积分 + AI 客服」全栈应用。

- **前端**（Vue 3，SPA）：登录/注册、菜单点单（搜索/分类/下单/模拟支付）、我的订单（支付/取消）、AI 客服（SSE 流式打字机 + 参考来源 + 降级提示）。
- **Java 后端**（:8080）：
  - `POST /api/auth/register|login`、`POST /api/auth/logout`（登出暂未接 Redis 黑名单）
  - `GET /api/drinks`、`GET /api/drinks/{id}`（公开）；`POST /api/drinks`、`PATCH /api/drinks/{id}/stock`（仅 ADMIN）
  - `POST /api/orders`、`GET /api/orders/my`、`GET /api/orders/{id}`、`POST /api/orders/{id}/pay`、`POST /api/orders/{id}/cancel`（需登录，校验归属防 IDOR）
  - `POST /api/ai/recommend`、`POST /api/ai/chat`、`GET /api/ai/chat/stream`（SSE）
  - `@Scheduled` 每分钟取消 30 分钟未支付订单并回补库存；`@OperationLog` AOP 审计
  - 支付成功后事务提交后发 RabbitMQ Topic（`milktea.order.exchange`, routing key `order.paid`）→ `CouponConsumer` 发券、`PointsConsumer` 加积分（手动 ACK + Redis 去重 + DB 唯一索引幂等 + 死信队列）
  - 菜单详情 Redis Cache-Aside（空值防穿透、TTL 随机化；Redis 异常自动回退 DB）
- **Python AI 服务（v0.7.0 核心，:8000）**：
  - `GET /health`（含 `llm_enabled`、`kb_version`）、`GET /metrics`（Prometheus 指标）、`POST /api/ai/recommend`（仍为规则推荐，未接 LLM）
  - `POST /api/rag/chat`、`POST /api/rag/chat/stream`（SSE）：安全护栏 → 会话历史 → 缓存 → 混合检索（qwen3-embedding-8b + Qdrant + 纯 Python BM25 → RRF → 可选 Rerank）→ Prompt(版本化) → OpenCode Go `deepseek-v4.1-flash` 真模型（流式/非流式）→ 输出清理/引用校验 → Redis 会话/缓存。
  - 关键文件：`llm_client.py`、`prompts.py`、`embeddings.py`、`chunking.py`、`vector_store.py`、`ingest.py`、`bm25_index.py`、`fusion.py`、`query_rewrite.py`、`rerank.py`、`context_builder.py`、`retrieval.py`、`guardrails.py`、`session_store.py`、`cache.py`、`rate_limit.py`、`telemetry.py`、`evaluation/`、`tests/`（32 个 unittest）。
  - 未配置 LLM Key 或调用失败 → mock 模板 + `degraded=true`；向量失败 → BM25 → 旧关键词；Rerank 未配置自动跳过。
- **OpenCode Go 接入（已生效）**：`.env`（已 gitignore，不提交/不打印）配置 `LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`、`LLM_MODEL=deepseek-v4.1-flash`、`LLM_SESSION_HEADER=x-opencode-session`、`LLM_USER_AGENT=milktea-planet-ai/0.7.0`、`LLM_STREAM_INCLUDE_USAGE=false`；Embedding：`qwen3-embedding-8b`、dimension 1024、`EMBEDDING_SEND_DIMENSIONS=true`（Key 留空自动复用 `LLM_API_KEY`）；阈值/限流/`KB_VERSION` 等见 `.env`。文档：<https://opencode.ai/docs/console/go/>、模型元数据 <https://opencode.ai/zen/go/v1/models>。套餐定位 coding-agent 流量有额度/滥用监控，勿用于高并发业务。
- **Java 网关 v0.7 增强**：`AiChatRequest.sessionId` 透传；`AiResilienceService` + `Resilience4j`（`@CircuitBreaker/@Retry`，非流式，fallback 返回降级回答；4xx 转 `BusinessException` 不重试不熔断，返回 HTTP 400）；SSE `RagStreamClient` 透传 `X-Trace-Id` 与 `session_id`；RestTemplate 超时 35s。
- **模块七 + 附录 H 已写入笔记（2026-12-19）**：AI 工程化实战 10 课 + 附录 G/H；`milktea-planet` 已落地 v0.7 核心（P1–P7）并经真实 OpenCode Go + Qdrant + 全栈 Docker 联调通过，详见 `milktea-planet/README.md` 与 `notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。
- **鉴权**：Spring Security 6 `SecurityFilterChain`；`JwtAuthenticationFilter` 解析 `Authorization: Bearer <jwt>`；权限名 `ROLE_<JWT角色>`（`hasRole("ADMIN")`）；`@AuthenticationPrincipal Long memberId` 取当前会员。
  - 安全配置要点：CSRF 关闭、无状态 Session、CORS 允许 `localhost:*`、`DispatcherType.ASYNC/ERROR` permitAll（SSE 异步派发需要）。
- **默认账号**（密码 `123456`，BCrypt 哈希已写入 `sql/init.sql`）：
  - `13800000001` 小甜（MEMBER）
  - `13800000002` 店长（ADMIN）
- **访问地址**：前端 http://localhost ，后端 :8080（`/actuator/health`），AI 文档 http://localhost:8000/docs ，RabbitMQ 管理后台 http://localhost:15672（`admin` / `admin123`）。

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

- 后端测试：`JwtUtilsTest` 3 个用例通过；Python 单元测试 **32 个通过**（`cd ai-service && ./.venv/Scripts/python.exe -m unittest discover -s tests`；覆盖 LLM 重试/流式、Prompt、分块、Embedding、BM25/RRF、护栏、会话/缓存/令牌桶、OpenCode 请求头）。
- 前端构建：Vite 6 成功，约 1701 modules；Element Plus 全量引入导致主 chunk >1MB（有警告，属已知优化项）。
- 本地 Python：`ai-service/.venv/Scripts/python.exe`（依赖含 jieba、redis、prometheus-client；Docker 镜像用清华 PyPI 镜像构建）。
- 评估命令：`evaluation/evaluate_retrieval.py --gate`（需要 Qdrant + Embedding 环境）、`evaluation/evaluate_generation.py --limit 15`（需要服务与 LLM Key）；报告在 `ai-service/evaluation/reports/`。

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
- 全栈 7 容器（mysql/redis/rabbitmq/qdrant/ai/java/frontend）healthy/up；`/metrics` 暴露全部核心指标；`.github/workflows/ci.yml` 已添加（未在 GitHub 跑）。
- 详细记录与剩余项见 `notes/08-附录/H-v0.7落地记录与OpenCodeGo配置.md`。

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
| 实体 | `backend/.../entity/{Member,Drink,Order,OrderItem,ChatHistory}.java` |
| DTO（含校验注解） | `backend/.../dto/*.java`（记录类；`AiRecommendResponse` 的 `priceCents` 序列化为 `price_cents`） |
| Mapper 接口 + XML | `backend/.../mapper/*.java` + `backend/src/main/resources/mapper/*.xml` |
| 登录/注册 | `AuthController` → `AuthServiceImpl` → `MemberMapper`；`security/JwtUtils`, `JwtAuthenticationFilter`, `config/SecurityConfig` |
| 饮品/缓存 | `DrinkController` → `DrinkServiceImpl`（Redis Cache-Aside，key `milktea:drink:{id}`） |
| 订单事务/MQ | `OrderController` → `OrderServiceImpl` → `OrderMapper.xml`；`mq/OrderPaidPublisher`, `CouponConsumer`, `PointsConsumer` |
| RabbitMQ 声明 | `config/RabbitConfig.java`（队列/交换机/死信/`Jackson2JsonMessageConverter`） |
| 定时取消 | `task/OrderTimeoutTask.java` → `OrderService.cancelTimeoutOrders(30)` |
| AI 网关 | `client/AiServiceClient.java`（RestTemplate，超时/降级）、`client/RagStreamClient.java`（JDK HttpClient 读 SSE 并转发 `SseEmitter`）、`controller/AiChatController.java`（Redis 限流 10 次/分钟 + 写 chat_history） |
| 线程池 | `config/AsyncConfig.java`（`notifyExecutor`、`streamingExecutor`） |
| AOP 审计 | `annotation/OperationLog.java`、`aspect/OperationLogAspect.java` |
| Python AI | `ai-service/ai_service.py`（接口/模型/生成/RAG/流式）、`ai-service/knowledge_base.py`（6 条知识 + 检索） |
| 前端入口 | `frontend/src/main.js`, `App.vue`, `router/index.js`（登录守卫）, `stores/auth.js`, `api/http.js`（Axios 拦截器：Token、解包 `Result.data`、401 跳登录）, `api/ai.js`（`askAiStream` fetch 流解析 SSE） |
| 前端页面 | `frontend/src/views/{LoginView,DrinkListView,OrderListView,AiChatView}.vue`、`layouts/MemberLayout.vue` |
| 部署 | `docker-compose.yml`、`frontend/nginx.conf`（SPA 回退 + `/api` 反代 + `proxy_buffering off`）、各模块 `Dockerfile` |

### AI 服务配置速查

- Java 端通过 `AI_SERVICE_BASE_URL`（本地默认 `http://localhost:8000`，Compose 为 `http://python-ai:8000`）调 Python。
- 接入真实大模型：在 `milktea-planet/.env` 配 `LLM_BASE_URL`（OpenAI 兼容 `/v1` 地址）、`LLM_API_KEY`、`LLM_MODEL`，然后 `docker compose up -d python-ai` 重建容器（环境变量启动时读取）。推荐接口目前仍是规则推荐，未接 LLM。
- Compose 环境变量覆盖 Spring 配置：`SPRING_DATASOURCE_URL` 等，完整列表见 `docker-compose.yml` 与笔记附录 C。

---

## 6. 已知简化 / 可继续完善（除非用户要求，不要擅自大改）

- 测试：后端仅 `JwtUtilsTest` 3 个；无 Java 4xx/熔断单测、无 Controller/Service/Testcontainers 集成测试；Python 32 个单测。CI workflow 已写但未在 GitHub 实跑。
- 登出未实现 Redis JWT 黑名单；登录无失败限流；生产 HTTPS/密钥管理/actuator 暴露控制未做；compose 有默认密钥/密码（教学用，Key 在未跟踪的 `.env`）。
- 发 MQ 失败目前仅 catch 记日志（无 Outbox / 本地消息表补偿）；`chat_history` 仅非流式 `/api/ai/chat` 写入，流式 `/chat/stream` 暂未落库；`/api/ai/chat/stream` 失败前端未自动回退非流式；AI 推荐接口仍是规则推荐（未接 LLM）。
- AI 工程剩余：外部 Rerank 服务未接入（代码就绪，配置 `RERANK_URL` 即启用）；Ragas/LLM-Judge 未接入（仅轻量评估脚本，评估集 15 条）；Prometheus/Grafana/Jaeger 未加入 Compose、Java 自定义 Micrometer/OTel 指标未做（Python `/metrics` 已有）；反馈 API/UI（ai_feedback）未做；Qdrant Alias 蓝绿自动切换未做（靠 `KB_VERSION` 重新入库）；流式 Token 用量无法统计（stream_options 关闭）。后端/前端版本号已统一为 0.7.0。
- 前端：无管理员后台页、无 AI 推荐展示页；Element Plus 全量引入主 chunk 偏大；无 404 页。
- 业务：一次订单只能下一种饮品×数量，无购物车多商品；优惠券/积分表与消费者已通但下单未使用券/积分；订单状态无 `MAKING/DONE` 流转接口、无退款；定时任务多实例未加 ShedLock/XXL-JOB。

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

登录返回的 `data.token` 为 JWT（HS384，因为默认 secret 长度 ≥ 48 字节）；后续请求带 `Authorization: Bearer <token>`。
