# 模块六：AI 全栈进阶路线（从原型到生产级）

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 26 课：前端工程化实战 —— Vue 3 + Vite 对接奶茶星球后端](../05-模块五-AI全栈融合与部署/26-第26课-前端工程化实战Vue3.md) · ➡️ 下一站：[附录](../08-附录/README.md)

> 走到这里，「奶茶星球」已经是一个功能闭环、能部署运行的全栈项目。但"能跑"和"生产级"之间还有一段路。本模块不写完整代码，而是给你**方向 + 概念地图 + 学习顺序**，避免漫无目的地追新名词。

---

## 1. AI 工程化深化：把"演示级 RAG"做成"可用级 RAG"

### 1.1 向量数据库选型

| 数据库 | 特点 | 适合 |
| :--- | :--- | :--- |
| **Milvus / Zilliz Cloud** | 专用向量库，分布式架构，支持 HNSW/IVF/DiskANN/GPU 索引，十亿级向量 | 大规模、企业级、独立部署（国内最流行） |
| **Qdrant** | Rust 编写，单二进制易部署，payload 过滤 + 混合查询强，HNSW 支持 | 中小团队、对过滤要求高、想快速上线 |
| **Pgvector** | PostgreSQL 扩展，向量与业务表在同一库，事务 + SQL 联合查询 | 已用 PostgreSQL、数据量千万级以内（很省事） |
| **Elasticsearch / OpenSearch** | 全文检索引擎增加 `dense_vector`，BM25 + 向量混合检索天然一体 | 已有全文检索需求/ELK 栈 |
| **Redis Stack (RediSearch)** | 基于 Redis 的向量检索，低延迟、可做缓存 + 向量一体化 | 已有 Redis、小规模、低延迟缓存型检索 |
| **Chroma / FAISS / LanceDB** | 轻量本地/嵌入式/原型工具 | 学习、PoC、桌面应用；不建议直接承载高并发生产 |

> 选型原则：先看**数据量、QPS、过滤条件、是否已有基础设施**，不要为了"先进"直接上分布式。

### 1.2 Embedding、分块、混合检索与重排

- **Embedding 模型**：`bge-m3`（中文强、多语言、支持稠密 + 稀疏 + 多向量）、`bge-large-zh-v1.5`、`text-embedding-3-small/large`、通义 `text-embedding-v3`。关键：**入库和查询必须用同一个模型/版本**，模型换了要全量重建索引。
- **分块策略**：固定长度（300~800 字、重叠 10~15%）→ 结构感知（标题/段落/句子）→ 语义分块 → **父子块**（小块检索、大块喂给 LLM）。分块质量对 RAG 影响可能比换模型更大。
- **混合检索（Hybrid）**：向量检索（语义）+ BM25（关键词精确匹配，如券码、型号、编号）→ 用 **RRF（Reciprocal Rank Fusion）** 融合排序。
- **Rerank**：Cross-Encoder（如 `bge-reranker-v2-m3`）对召回 Top 20 精排取 Top 3~5；延迟略增但准确率提升明显。
- **查询改写**：多轮指代消解、把用户口语问题改写成检索友好查询（HyDE、子问题拆解）。
- **文档解析**：PDF 排版/表格/扫描件需要专门工具（`unstructured`、`MinerU`、`Apache Tika`、OCR）；解析质量差，后面全白做。
- **评估**：RAGAS（faithfulness / answer relevancy / context precision / context recall）、自建金标问题集、线上点赞点踩与坏例归因。

### 1.3 Java 侧 AI 生态：不必事事都写 Python

| 框架 | 定位 | 能做什么 |
| :--- | :--- | :--- |
| **Spring AI** | Spring 官方 AI 工程框架 | `ChatClient` 统一调用多家模型、结构化输出、Prompt 模板、ChatMemory、**VectorStore 抽象**（PGVector/Milvus/Redis/Qdrant 等）、**RAG Advisor**、Tool Calling（`@Tool`）、MCP 支持、观测（Micrometer） |
| **LangChain4j** | Java 版 LangChain | `AiServices` 声明式接口、ChatMemory、RAG（`EmbeddingStore`、`ContentRetriever`）、Tools、各模型供应商集成 |

**什么时候用 Spring AI / LangChain4j？** 团队以 Java 为主、不想维护双语言部署、需求集中在"调模型 + 简单 RAG + 工具调用"时，可以直接在 Spring Boot 里实现；需要最新模型能力/复杂 Agent 编排/大量 Python 数据处理库时，保留 Python AI 服务更好。混用也很常见：Java 管业务，Python 管实验性 AI 能力。

### 1.4 MCP（Model Context Protocol）

Anthropic 提出的开放协议，统一"AI 应用 ↔ 外部工具/数据源"的接入方式：**Host（AI 应用）↔ Client ↔ Server（提供 Tools / Resources / Prompts）**，基于 JSON-RPC，可用 stdio 或 HTTP/SSE 传输。类比"AI 世界的 USB-C 接口"：工具提供方实现一次 MCP Server，任意支持 MCP 的模型客户端都能调用；Spring AI 和 Python MCP SDK 都支持。学习顺序：先理解 Function Calling/Tool Use，再学 MCP。

---

## 2. 后端工程与架构演进

### 2.1 单体 → 微服务：不要过早拆

```text
模块化单体（推荐起点）                 微服务
┌─────────────────────────┐        ┌──────────┐ ┌──────────┐ ┌──────────┐
│ 奶茶星球后端（一个进程）  │  ───▶  │ 会员服务  │ │ 订单服务  │ │ AI 网关  │
│ 模块边界清晰：用户/订单/   │        └────┬─────┘ └────┬─────┘ └────┬─────┘
│ 商品/营销/AI 网关         │             └── 注册中心 / 配置中心 / 网关 / 链路追踪 ──┘
└─────────────────────────┘
```

- **先模块化单体**：包/模块边界清晰、单一部署、事务简单、调试方便；只有当**团队规模、独立扩缩容、故障隔离、独立发布**确实需要时才拆微服务。
- **Spring Cloud 技术栈（国内常用）**：Spring Cloud Gateway（统一网关）、Nacos（注册中心 + 配置中心）、OpenFeign（声明式 HTTP 调用）、Sentinel（限流降级熔断）、Seata（分布式事务，谨慎使用）、Sleuth/Micrometer Tracing + Zipkin/SkyWalking（链路追踪）。
- **服务通信**：同步 REST/OpenFeign、gRPC（Protobuf 二进制，性能高、强契约）；异步 **Kafka**（高吞吐、分区顺序、可回溯日志，适合事件流/大数据）/ **RocketMQ**（事务消息、延迟消息，国内电商常用）/ RabbitMQ（轻量灵活路由、低延迟，适合业务解耦与任务分发）。
- **分布式一致性**：能不用分布式事务就不用；优先**最终一致**：本地事务 + **Outbox 本地消息表** + MQ 重试、幂等消费、对账补偿；Saga/TCC 只在必须时使用。
- **架构模式**：CQRS（读写分离/读模型）、Event Sourcing（事件溯源，慎用）、API 网关聚合、BFF。

### 2.2 稳定性与性能

- **Resilience4j**：`@CircuitBreaker`、`@RateLimiter`、`@Retry`、`@Bulkhead`、`@TimeLimiter`（替代已停更的 Hystrix）；配合 Actuator 暴露指标。
- **缓存分层**：Caffeine（本地堆缓存，微秒级、防 Redis 网络开销）+ Redis（分布式共享）+ 数据库；注意本地缓存一致性（MQ 广播失效/短 TTL）。
- **数据库**：连接池调优（HikariCP `maximumPoolSize` 与 DB 连接上限匹配）、读写分离、分库分表（ShardingSphere，最后手段）、慢 SQL 治理、索引优化。
- **JVM**：G1 调优（停顿目标、Region）、ZGC 在超大堆/低延迟场景；GC 日志 + 堆 dump 分析；容器内 `MaxRAMPercentage`。
- **压测与容量**：JMeter / k6 / wrk；观察 P95/P99、错误率、QPS、资源利用率、线程池队列长度；容量评估后设置合理限流阈值。

---

## 3. 可观测性（Observability）：出了问题能定位

| 支柱 | 工具链 | 项目落地 |
| :--- | :--- | :--- |
| **日志 Logs** | SLF4J + Logback（JSON 结构化输出）、MDC traceId、ELK（Elasticsearch + Logstash + Kibana）/ Loki + Grafana / 阿里云 SLS | 第 21 课 ApiLogAspect 加 traceId，并透传到 Python 服务（Header）与 MQ 消息 |
| **指标 Metrics** | Spring Boot Actuator + Micrometer → Prometheus → Grafana | JVM（堆、GC、线程）、HTTP 请求量/耗时、HikariCP、Redis、MQ 队列长度、业务指标（下单数、支付成功率、AI 降级次数） |
| **链路追踪 Tracing** | Micrometer Tracing + OpenTelemetry → Jaeger / Tempo / Zipkin；SkyWalking | 一次请求经过 Java 网关 → Python AI → 数据库的完整调用链与各段耗时 |
| **AI 可观测** | Langfuse / LangSmith / OpenLLMetry / Phoenix | Prompt 版本、Token 用量与成本、模型延迟、检索命中、答案质量评估、用户反馈 |

**告警与 SLO**：给核心接口定 SLO（如可用性 99.9%、P99 < 500ms），基于错误预算告警；告警要分级（P0 电话、P1 群消息）、避免告警风暴。**Actuator 端点要鉴权/只暴露 health/metrics 必要项**，不能把 `/actuator/env` 暴露公网。

**部署/发布**：CI/CD（GitHub Actions / GitLab CI / Jenkins）：编译测试 → 镜像构建扫描 → 推送仓库 → 部署；灰度/蓝绿发布、优雅停机（Spring Boot `server.shutdown=graceful`）、健康探针（K8s liveness/readiness）、配置与密钥分离。

---

## 4. 前端交互：流式输出与体验

| 对比 | SSE（Server-Sent Events） | WebSocket |
| :--- | :--- | :--- |
| 通信方向 | 服务器 → 客户端单向 | 全双工双向 |
| 协议 | 普通 HTTP（`text/event-stream`） | `ws://` / `wss://` 独立协议（HTTP Upgrade） |
| 重连 | 浏览器 `EventSource` 自动重连 | 需自己实现心跳与重连 |
| 认证/Header | 原生 `EventSource` 不能带自定义 Header，只能 Cookie/URL 参数；可用 fetch 流式读绕过 | 握手时可带 Cookie，也可 token 放子协议/首条消息 |
| 适用 | LLM 流式回答（打字机）、进度推送、通知 | 实时聊天室、协同编辑、语音/实时双向交互 |

- Java 实现：Spring MVC `SseEmitter` 或 WebFlux `Flux<ServerSentEvent>`；Python FastAPI `StreamingResponse` + LLM `stream=True`。
- 关键细节：关闭 Nginx 缓冲（`X-Accel-Buffering: no`）、代理超时调大、客户端中断时取消下游 LLM 请求、异常/结束时发送事件标记、最后保存完整历史。
- 前端：流式 Markdown 增量渲染、**DOMPurify** 防 XSS、代码高亮、停止生成按钮（AbortController）、加载状态、引用来源卡片、反馈按钮（👍/👎）。
- **本项目已在第 26 课落地 Vue 3 + Vite 正式前端工程 `frontend/`**：Axios 拦截器（Token/Result/401）、Pinia 登录态、Vue Router 守卫、菜单点单、订单列表、AI 客服 SSE 打字机与 Nginx 容器化部署。
- 其他框架选项：React + Next.js、Nuxt 3 等；与企业已有前端团队协作时以接口契约为准，前端不做业务逻辑（鉴权判断只做展示，真正鉴权在后端）。

---

## 5. 模型与 Agent 演进

### 5.1 本地模型部署与微调

| 方式 | 工具 | 说明 |
| :--- | :--- | :--- |
| 本地推理（开发/小规模） | **Ollama**（一键拉模型、兼容 OpenAI API）、LM Studio | 上手快，适合 PoC 和私有化演示 |
| 生产推理服务 | **vLLM**（PagedAttention、Continuous Batching、高吞吐）、TGI、SGLang | 高并发 GPU 推理，兼容 OpenAI API，方便 Java/Python 调用 |
| 量化 | GGUF（llama.cpp 生态，CPU/Mac）、AWQ / GPTQ（GPU） | 降低显存/成本，精度有取舍；结合业务评估 |
| 微调 | **LoRA / QLoRA**（PEFT 库） | 低成本对少量参数微调，适合固定风格/格式/领域任务 |

**什么时候微调，什么时候 RAG？** 需要**更新事实知识、私有文档问答、可溯源** → 优先 RAG；需要**固定输出风格/格式、领域术语习惯、特定任务蒸馏** → 可以 LoRA 微调；两者可以结合（基座微调 + RAG 检索外部知识）。**大多数企业场景 RAG 的 ROI 远高于微调。**

### 5.2 从 RAG 到 Agent：让 AI 会"动手"

- **Tool Calling / Function Calling**：模型根据用户意图决定调用哪个工具（HTTP API / 数据库查询 / 发券），返回结构化参数；系统执行工具并把结果回传模型继续推理。Java 侧可以把工具暴露为内部 API，Python 侧用 LangChain/LlamaIndex/Spring AI 的 `@Tool` 注册。
- **ReAct 循环**：Thought（思考）→ Action（调工具）→ Observation（看结果）→ 重复直到给出 Final Answer；需要设置**最大迭代步数、工具权限、超时**。
- **奶茶星球的 Agent 想象**：用户说"帮我用最划算的券点一杯热的低糖奶茶" → Agent 查会员等级/可用券 → 查菜单与库存 → 计算最优组合 → 创建待支付订单 → 提示用户确认支付。涉及写操作必须**人工确认/权限控制/幂等/审计**。
- **多 Agent 编排**：Supervisor/路由模式、专家 Agent 分工；注意复杂度与成本，小团队先从"单 Agent + 少量工具"开始。
- **MCP**：标准化工具接入，详见 1.4。
- **安全护栏**：Prompt 注入防护（不信任外部文本）、工具最小权限（只能查自己的订单）、敏感操作二次确认、输出内容审核、完整审计日志、限流与成本上限、Human-in-the-loop。

---

## 6. 推荐学习资源与阅读源码清单

### 经典书籍 / 课程

| 领域 | 资源 | 怎么用 |
| :--- | :--- | :--- |
| Java 语言与最佳实践 | 《Effective Java》（Joshua Bloch，第 3 版） | 每天读 2 条，对照自己代码改 |
| Java 并发 | 《Java 并发编程实战》（Brian Goetz）、JUC 源码 | 重点：JMM、`AbstractQueuedSynchronizer`、`ThreadPoolExecutor`、`ConcurrentHashMap` |
| 计算机系统 | **CS:APP**《深入理解计算机系统》、**OSTEP**《操作系统：三易其稿》 | 理解内存、缓存、进程/线程、虚拟内存（免费在线 OSTEP） |
| 数据系统 | **DDIA**《数据密集型应用系统设计》（Martin Kleppmann） | 分布式、复制、分区、一致性、流处理的最佳通识 |
| 数据库 | 《MySQL 技术内幕：InnoDB 存储引擎》/ 官方文档 | 事务、索引、MVCC、锁；配合 `EXPLAIN` 实践 |
| Spring | Spring Boot / Spring Framework / Spring Security 官方文档、Spring Boot 源码 | 读自动配置源码：`spring-boot-autoconfigure`、`spring.factories`/`AutoConfiguration.imports` |
| Redis | 《Redis 设计与实现》（黄健宏）、redis.io 文档 | SDS、跳表、渐进式 rehash、持久化 |
| 网络 | 《图解 HTTP》《HTTP 权威指南》《计算机网络：自顶向下方法》 | HTTP 缓存、HTTPS、REST、SSE/WebSocket |
| RAG / LLM 应用 | RAG 原始论文（Lewis et al., 2020）、OpenAI Cookbook、Qdrant/LangChain/LlamaIndex 文档、FastAPI 官方文档 | 先跑通一个最小 RAG，再逐项加混合检索/Rerank/评估 |
| 容器 | Docker 官方文档（Get Started）、Compose 规范 | 自己从零写 Dockerfile 多阶段构建 |

### 值得亲手读的关键源码（按优先级）

1. **JDK**：`ArrayList`（扩容）、`HashMap`（hash、resize、treeify）、`ThreadPoolExecutor`（execute 流程）、`ReentrantLock`/`AQS`（`AbstractQueuedSynchronizer`）、`String`（不可变）、`Integer.parseInt`。
2. **JUC**：`ConcurrentHashMap`、`CopyOnWriteArrayList`、`CompletableFuture`。
3. **Spring**：`@SpringBootApplication` 自动配置加载流程、`DispatcherServlet.doDispatch`、`@Transactional` 的 `TransactionInterceptor`、Spring AOP `JdkDynamicAopProxy`/`CglibAopProxy`。
4. **MyBatis**：`MapperProxy`、`SqlSessionFactoryBuilder`、`Executor` 体系、`ResultSetHandler`。
5. **Tomcat**：连接器/线程池、请求处理流程（建立"一个 HTTP 请求怎么变成 Controller 方法"的全局观）。

### 8 周动手路线（在现有项目上迭代）

| 周 | 任务 | 产出 |
| :--- | :--- | :--- |
| 第 1 周 | 把 v0.4 后端补全：所有接口 + 校验 + 全局异常 + JWT + 单元测试 | 完整可用的 REST API，`mvnw test` 通过 |
| 第 2 周 | 加入 Redis 缓存（Cache-Aside + 三大问题）、AOP 日志、定时取消订单 | 压测对比缓存前后 QPS/延迟 |
| 第 3 周 | 加入 RabbitMQ 支付事件（手动 ACK、死信、幂等） | MQ 管理后台可见消费链路 |
| 第 4 周 | 加入 Python FastAPI 推荐 + RAG 客服 + Java 网关（超时降级、限流） | 多语言全链路跑通 |
| 第 5 周 | Dockerfile 多阶段构建 + Compose 一键部署 + 健康检查 | 新机器 `docker compose up -d --build` 即可演示 |
| 第 6 周 | RAG 升级：接入 Embedding + 向量库（Qdrant/Pgvector）+ Rerank + 评估集 | 回答准确率/命中率对比报告 |
| 第 7 周 | 流式输出：Python StreamingResponse + Java SSE + 前端打字机效果 | 可中断的流式对话 |
| 第 8 周 | 可观测性：Actuator + Prometheus + Grafana + 结构化日志 traceId + 压测 | 监控面板截图 + 压测报告 + 复盘 |

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
