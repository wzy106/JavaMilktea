# 模块七：AI 工程化实战（第 27–36 课）

> 🧭 [返回总目录](../README.md) · ⬅️ 上一模块：[06-模块六-AI全栈进阶路线](../06-模块六-AI全栈进阶路线/README.md)

> **本模块项目目标**：完成 `MilkTea Planet v0.7` —— 把 v0.6 的「教学版 AI（默认 mock + 关键词检索）」升级为**可上线级别的 AI 应用**：
> - 接入真实大模型 + 真流式输出（OpenAI 兼容协议，可换 DeepSeek / 通义 / Kimi / OpenAI / Ollama / vLLM）
> - 文档分块 → Embedding → 向量数据库（Qdrant / Pgvector）知识入库 Pipeline
> - 混合检索（向量 + BM25）+ 查询改写 + Rerank + 引用/拒答
> - 完整 RAG 评估体系（评估集、离线指标、CI 门禁、线上反馈闭环）
> - Prompt 架构、多轮会话、防注入与 OWASP LLM Top 10 防护
> - 缓存、分布式限流、熔断重试降级、知识库无停机更新
> - Java 侧 AI 生态（Spring AI / LangChain4j）与 Python 微服务的取舍
> - Agent / Tool Calling / ReAct / MCP 实战
> - 可观测性（Prometheus + Grafana + OpenTelemetry + LLM 观测）与性能、成本优化
> - 生产级综合架构、CI/CD、SLO、上线检查清单

> **前置**：完成模块一～五（尤其第 23、25、26 课）。模块六是方向地图，本模块把地图上的每一项变成**可落地代码与验收标准**。
>
> **说明**：本模块是 v0.7 的完整实现指南，建议学完一课、在项目里完成对应的一个小任务，再进入下一课。
>
> **✅ 落地状态（2026-12-19，2026-12-20 增补 + 评估集扩充）**：`milktea-planet` 已按本模块落地 **v0.7.0 核心（P1–P7）+ 增补**：真实 LLM 流式（OpenCode Go）、Qdrant + qwen3-embedding-8b 入库、混合检索（BM25 + 向量 + RRF）与多轮改写、可选 Rerank（未配置自动跳过）、评估脚本与门禁（**评估集 60 条**：53 条知识问答 + 7 条拒答，含 8 条 hard、4 条多轮追问；`evaluate_generation.py` 支持多轮回放）、Prompt/护栏/Redis 会话、版本化缓存/令牌桶限流/Resilience4j 降级、Qdrant Alias 蓝绿更新、反馈闭环（`ai_feedback` + 👍/👎）、登录锁定/登出黑名单、流式 Token 计量、Python `/metrics` + Java `/actuator/prometheus` + Compose 可选 Prometheus/Grafana 观测栈、Element Plus 按需引入。实测 Python 69 个单测、Java 48 个单测通过；检索评估 60 条 `Hit/Recall@3=1.000`、`MRR@3=0.9906`、`NDCG@3=0.993`、拒答召回 1.000（7/7）、误拒答 0；生成评估 60 条（真实 LLM）`errors=0`、拒答准确率 1.000、`citation_rate=0.883`（53/53 有回答题带引用）、关键词覆盖 0.825、平均延迟 2.68s、4 条多轮全部命中；P0 Loop 工程基础设施：`scripts/verify.sh` / `scripts/eval.sh`（mock/real）、检索评估并发 + Embedding 磁盘缓存（60 条真实检索缓存后约 13s）、基线回退门禁（`evaluation/baselines/`）、CI 增加 Qdrant service + mock eval 并已在 GitHub Actions 跑通（`milktea-planet-ci #1` @ `8a71270`，4 job 全绿，约 44s）；P1：门禁配置化与 `.summary.json/.md` 报告摘要、护栏评估 35 条全过、流式 TTFT（真实 4 条 avg_ttft 3.284s / P95 7.71s）、LLM-as-Judge 独立评审模型（默认 glm-5.3，与生成模型解耦；真实 3 条 4.667/5.0/5.0，另 `--compare-model kimi-k3` 双评审一致率 0.889）、`export_bad_cases.py` 坏例导出、全链路 TraceId（Java TraceIdFilter + Python trace）、SLO 与 8 条 Prometheus 告警（promtool 校验通过）；P2：事务性 Outbox + 中继补偿（RabbitMQ 宕机演练通过）、Redis 定时任务分布式锁、阶段指标（TTFT/检索/LLM）与 Grafana 14 面板、`fault_drill.py` 故障演练、k6 `loadtest.js` 短压测、`ingest.py --prune-old` 旧集合清理；全栈经 Nginx+Java 联调并通过故障/蓝绿回滚演练。**完整实测数据、与教学版的差异和待办项见：[附录 H：v0.7 落地记录与 OpenCode Go 接入实测](../08-附录/H-v0.7落地记录与OpenCodeGo配置.md)。** 仍未完成：Ragas、OpenTelemetry/Jaeger 链路追踪、外部 Rerank 服务、Testcontainers/Playwright、语义缓存/Token 预算、知识库管理后台、Kubernetes/HTTPS 等。

---

## 📚 本模块课程

| 序号 | 课程 | 核心产出 / 练习 | 文件 |
| :--- | :--- | :--- | :--- |
| 27 | 接入真实大模型与流式输出 | `llm_client.py` 封装、真流式 SSE、结构化输出、错误重试 | [打开](27-第27课-接入真实大模型与流式输出.md) |
| 28 | Embedding、分块与向量数据库 | 文档入库 Pipeline、分块策略、Qdrant/Pgvector、增量更新 | [打开](28-第28课-Embedding分块与向量数据库.md) |
| 29 | 混合检索、查询改写与 Rerank | BM25 + 向量 + RRF + Cross-Encoder 重排 + 引用组装 | [打开](29-第29课-混合检索查询改写与Rerank.md) |
| 30 | RAG 评估与持续迭代 | 评估集、Hit/Recall/MRR/NDCG、Ragas、CI 评估门禁 | [打开](30-第30课-RAG评估与持续迭代.md) |
| 31 | Prompt 工程、多轮会话与 AI 安全 | 模板版本化、会话记忆、注入防护、OWASP LLM Top 10 | [打开](31-第31课-Prompt工程多轮会话与AI安全.md) |
| 32 | AI 服务工程化 | 语义缓存、Redis 令牌桶、Resilience4j、降级链、知识库蓝绿更新 | [打开](32-第32课-AI服务工程化缓存限流容错与更新.md) |
| 33 | Java AI 生态 | Spring AI（ChatClient / Advisor / VectorStore / Tool）与 LangChain4j 实战 | [打开](33-第33课-JavaAI生态SpringAI与LangChain4j.md) |
| 34 | Agent 与工具调用 | Tool Calling 循环、安全护栏、ReAct、MCP Server/Client 实战 | [打开](34-第34课-Agent与工具调用MCP实战.md) |
| 35 | 可观测性、性能与成本 | Micrometer + Prometheus + Grafana + OpenTelemetry + Token 成本账 | [打开](35-第35课-可观测性性能与成本优化.md) |
| 36 | 生产级 AI 全栈综合实战 | v0.7 目标架构、Compose 扩展、CI/CD、SLO、上线验收 | [打开](36-第36课-生产级AI全栈综合实战.md) |

**配套附录**：[附录 G：AI 工程化术语速查与上线清单](../08-附录/G-AI工程化术语与上线清单.md)

---

## 🗺️ 本模块在 v0.7 中的目标架构

```text
前端（Vue 3，SSE 打字机 + 反馈按钮）
   │  /api/ai/**
   ▼
Java 网关（鉴权 / 令牌桶限流 / 熔断重试 / 结果缓存 / 用户反馈 / traceId 透传）
   │  HTTP + JSON / SSE
   ▼
Python AI 服务（FastAPI）
   ├── 安全护栏（长度、注入检测、PII 脱敏）
   ├── 多轮会话（Redis 记忆 + 查询改写）
   ├── 检索流水线：BM25 + 向量检索 → RRF 融合 → Rerank 精排
   ├── Prompt 模板（版本化）→ LLM 流式生成（OpenAI 兼容）
   ├── 精确/语义缓存、限流、降级链
   └── 评估指标、Token 用量与调用追踪
   │
   ├──▶ Qdrant / Pgvector（向量库）
   ├──▶ Redis（会话、缓存、限流、KB 版本）
   └──▶ 大模型 API / vLLM / Ollama
```

**可观测性外挂**：Prometheus + Grafana（指标面板）、OpenTelemetry Collector + Jaeger/Tempo（链路）、Langfuse（LLM 调用与 Prompt 版本观测，可选）。

---

## 📦 目录演进建议（在现有 `milktea-planet/ai-service/` 上扩展）

```text
ai-service/
├── ai_service.py              # FastAPI 入口（v0.6 现有）
├── knowledge_base.py          # 种子知识库（保留可作兜底检索）
├── llm_client.py              # 第 27 课：真实 LLM 客户端（普通 + 流式 + 重试）
├── embeddings.py              # 第 28 课：Embedding 客户端
├── chunking.py                # 第 28 课：分块
├── vector_store.py            # 第 28 课：Qdrant 封装（可换 Pgvector）
├── ingest.py                  # 第 28 课：知识入库 CLI
├── retrieval.py               # 第 29 课：BM25 + 向量 + RRF + Rerank
├── query_rewrite.py           # 第 29 课：多轮指代改写
├── prompts.py                 # 第 31 课：版本化 Prompt 模板
├── guardrails.py              # 第 31 课：输入/输出安全检查、脱敏
├── session_store.py           # 第 31 课：Redis 会话记忆
├── cache.py                   # 第 32 课：精确缓存 / 语义缓存
├── rate_limit.py              # 第 32 课：Redis 令牌桶 Lua
├── telemetry.py               # 第 35 课：Prometheus 指标 + OTel + 结构化日志
├── agent.py                   # 第 34 课：Tool Calling Agent 循环
├── mcp_server.py              # 第 34 课：MCP 工具服务（可选）
├── evaluation/
│   ├── dataset.jsonl          # 第 30 课：金标评估集
│   ├── evaluate_retrieval.py  # 第 30 课：检索指标
│   └── evaluate_generation.py # 第 30 课：生成指标（Ragas / 离线降级）
└── tests/                     # 单元测试 + 评估门禁
```

---

## 🧪 每个阶段怎么验收

每课末尾都有「课后练习 / 验收」。最低要求：

- 代码能本地/容器运行，有可复现的命令；
- 关键路径有单测或评估脚本；
- 有降级方案：**LLM 挂了、向量库挂了、Rerank 挂了，用户得到的是降级回答而不是 500**；
- 指标能看：延迟、Token、降级率、检索命中情况；
- 安全不倒退：密钥不进仓库，前端渲染防 XSS，写操作工具需确认。

---

> 🧭 [返回总目录](../README.md) · [开始第 27 课](27-第27课-接入真实大模型与流式输出.md)
