# CLAUDE.md — JavaLearn / 「奶茶星球 MilkTea Planet」

> 给新会话里的 Claude：先读本文件，再看 `notes/00-新手上路指南.md` 与 `milktea-planet/README.md`。
> 最后更新：2026-12-19。用户是中文学习者，项目入门阶段，回答用中文，先结论后细节，代码与原理并重。
>
> Git：`JavaLearn/` 已初始化为独立仓库（分支 `main`，未配置 remote，不提交到 GitHub；也**不要提交到上层家目录仓库 `wzyhome`**）。已有提交：`06bf255` 基线（v0.6）、`e07f5f4` 模块七/附录 G 文档；后续 v0.7 P1/P2 升级代码改动在工作区（按用户要求再提交）。

---

## 1. 这个目录里有什么

```text
C:\Users\wzyls\Desktop\JavaLearn\
├── CLAUDE.md                        # 本文件（项目上下文，新会话先读）
├── Javanode.md                      # 原始完整笔记（单文件，36 课 + 加餐 + 7 附录 + 结语，含模块七 AI 工程化实战；约 1.05MB / 76 万字符，20,238 行）
├── notes/                           # 分层分册版笔记（与 Javanode.md 内容同步的拆分副本）
│   ├── README.md                    # 分册总目录（先看这个）
│   ├── 00-新手上路指南.md            # 零基础入门路线（玩起来 → 三条链路 → 选路线 → 动手）
│   ├── 00-项目总览与学习路线.md
│   ├── 01-模块一-Java基础与面向对象/ … 06-模块六-AI全栈进阶路线/
│   ├── 07-模块七-AI工程化实战/        # 第 27–36 课（第二册）：真 LLM 流式、向量库、混合检索/Rerank、评估、安全、工程化、Java AI 生态、Agent/MCP、观测成本、生产实战
│   └── 08-附录/                     # A 数据库脚本、B 依赖、C 配置对照、D 踩坑、E 面试、F 验收、G AI 工程化术语与上线清单、结语
└── milktea-planet/                  # 可运行的全栈项目（按笔记搭建，v0.6）
    ├── README.md                    # 架构、启动、已实现功能、简化项、构建与联调记录（改代码后要更新它）
    ├── .env.example / .gitignore
    ├── docker-compose.yml           # 6 服务：mysql / redis / rabbitmq / python-ai / java-backend / frontend
    ├── sql/init.sql                 # 建库建表 + 种子数据（顶部有 SET NAMES utf8mb4;）
    ├── backend/                     # Java 21 + Spring Boot 3.3.5 + MyBatis + Redis + RabbitMQ + Security/JWT + AOP
    │   ├── pom.xml, mvnw, mvnw.cmd, .mvn/wrapper/…（Maven Wrapper 3.9.9）
    │   ├── Dockerfile               # 多阶段构建（JDK 打包 → JRE 运行，COPY 到 /app/app.jar）
    │   └── src/main/java/com/milktea/planet/…（55 个主源文件）+ src/test/…（JwtUtilsTest 3 用例）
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
- **Python AI 服务**（:8000）：
  - `GET /health`、`POST /api/ai/recommend`（规则推荐，**未接 LLM**）
  - `POST /api/rag/chat`、`POST /api/rag/chat/stream`：知识库检索 → 拼 Prompt → 生成回答。
  - `generate_answer()`：**未配置 `LLM_BASE_URL/LLM_API_KEY` 时走 mock 模板回答**（当前运行状态即如此）；配置后调用 OpenAI 兼容 `/chat/completions`（默认 `LLM_MODEL=deepseek-chat`，可换通义/DeepSeek/OpenAI/Ollama/vLLM 等）。
  - 检索为中文二元组/停用词打分，无向量库（是笔记模块六的进阶方向）。
- **v0.7 升级进行中（2026-12-19）**：AI 服务已完成模块七 P1（`llm_client.py`/`prompts.py`，真实 LLM 与 `stream=True` 真流式，缺省降级 mock 且 `degraded=true`）与 P2（`chunking.py`/`embeddings.py`/`vector_store.py`/`ingest.py`，Compose 新增 qdrant 服务；本地已用伪向量入库验证 6 chunks 幂等）。新增 17 个 Python unittest 全过。当前仅 `milktea-qdrant` 与 `milktea-ai` 容器在运行；检索链路仍用旧的 `retrieve_context`（P3 再接混合检索/Rerank）。详见 `milktea-planet/README.md` 文末「v0.7 AI 工程化升级进度」。
- **模块七（第 27–36 课）与附录 G 已写入笔记（2026-12-19）**：AI 工程化实战全 10 课 + 术语/上线清单，是 v0.7 的实现指南与验收标准。项目正按 P1–P8 分阶段升级，已完成 P1/P2，其余待继续并同步更新 README。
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
cd backend && ./mvnw clean package    # 产出 target/milktea-planet-backend-0.6.0.jar
# 若需直接调用 Maven：C:/Users/wzyls/.m2/tools/apache-maven-3.9.9/bin/mvn

# 前端
cd frontend && npm run build          # 产出 dist/；开发 npm run dev（:5173，代理 /api -> :8080）

# Python（ai-service/.venv 已创建并装好依赖）
cd ai-service && python -m py_compile ai_service.py knowledge_base.py
# 或 ./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

- 后端测试：`JwtUtilsTest` 3 个用例（生成解析、短密钥拒绝、篡改 token 拒绝），当前 `mvnw clean package` 全部通过。
- 前端构建：Vite 6 成功，约 1701 modules；Element Plus 全量引入导致主 chunk >1MB（有警告，属已知优化项）。
- 本地 Python 快速验证：`ai-service/.venv/Scripts/python.exe`，FastAPI `TestClient` 已验证 health/推荐/RAG 命中/未命中/SSE。

---

## 4. 已完成的验证（2026-12-19，Docker 全栈联调通过）

- 6 容器全部 healthy/up；`/` 返回 SPA、`/actuator/health` = `{"status":"UP"}`。
- Nginx `/api` 反代 → 登录种子会员 200 返回 JWT；无 Token `/api/orders/my` 401；MEMBER 调 `POST /api/drinks` 403。
- 下单 100→98 库存、总价 3100 分；模拟支付后订单 `PAID`，CouponConsumer 发券（500 分）、PointsConsumer 加积分（+31）并写流水。
- 下单后取消：订单 `CANCELLED`，库存回补。
- AI 推荐返回「生椰拿铁」；RAG 命中带来源、无关问题 `hit=false`；SSE 经 Nginx→Java `SseEmitter`→Python `StreamingResponse` 逐块到达（21 个 delta + done）。
- 管理员新增饮品/改库存、参数校验 400、注册新会员均通过。
- **联调后已重新导入 `sql/init.sql` 并 `FLUSHDB` Redis**：数据库处于初始干净状态（饮品 波霸奶茶 1550/100、满杯柠檬茶 1200/80、生椰拿铁 1800/60；2 个种子账号；无订单/聊天记录）。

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

- 仅 `JwtUtilsTest` 3 个测试；无 Controller/Service/集成测试、无 CI。
- 登出未实现 Redis JWT 黑名单；登录无失败限流；生产 HTTPS/密钥管理/actuator 暴露控制未做；compose 有默认密钥/密码（教学用）。
- 发 MQ 失败目前仅 catch 记日志（无 Outbox / 本地消息表补偿）；`chat_history` 仅非流式 `/api/ai/chat` 写入，流式 `/chat/stream` 暂未落库；`/api/ai/chat/stream` 失败前端未自动回退非流式。
- 前端：无管理员后台页、无 AI 推荐展示页；Element Plus 全量引入主 chunk 偏大；无 404 页。
- 业务：一次订单只能下一种饮品×数量，无购物车多商品；优惠券/积分表与消费者已通但下单未使用券/积分；订单状态无 `MAKING/DONE` 流转接口、无退款；定时任务多实例未加 ShedLock/XXL-JOB。
- 笔记模块六是路线图；**模块七已给出完整 AI 工程化实战内容（文档+代码示例）**，但 `milktea-planet` 项目代码尚未实现这些升级（仍 v0.6）。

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
