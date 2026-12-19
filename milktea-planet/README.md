# 🧋 奶茶星球 MilkTea Planet

> 按 `notes/` 分层笔记搭建的「智能点单 + AI 客服」全栈项目骨架（v0.6）。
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
# 后端：编译 + 单元测试 + 打包 target/milktea-planet-backend-0.6.0.jar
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
- **AI 工程化实战（第二册，v0.7 升级指南）**：`../notes/07-模块七-AI工程化实战/README.md` —— 真模型流式、向量库/Qdrant、混合检索+Rerank、评估、安全、限流容错、Spring AI/LangChain4j、Agent/MCP、可观测性与上线。**注意：当前项目代码仍是 v0.6 骨架（AI 默认 mock/关键词检索），尚未按模块七改造。**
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

### 骨架阶段的有意简化（后续按笔记继续迭代）

- 定时任务未接入 ShedLock/XXL-JOB（多实例部署时依赖条件更新幂等兜底，见笔记第 22 课）。
- 发券/积分消费者为最小可用实现；生产可补充本地消息表（Outbox）与延迟重试（笔记第 19 课）。
- 登出暂未接入 Redis JWT 黑名单（笔记第 20 课扩展）。
- 前端 AI 客服页默认走流式接口，暂未自动回退到非流式 `/api/ai/chat`；可按需在 `onError` 中补充。
- 自动生成的单元测试目前覆盖 JWT 工具类（3 个用例）；其余业务测试可按第 22 课加餐继续补齐。

## 构建验证记录

- 后端：`./mvnw clean package` ✅ —— 55 个 Java 源文件编译通过，`JwtUtilsTest` 3/3 通过，产出 `backend/target/milktea-planet-backend-0.6.0.jar`（Spring Boot 可执行 JAR）。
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
