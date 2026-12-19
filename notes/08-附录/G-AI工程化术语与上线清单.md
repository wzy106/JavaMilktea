# 📎 附录 G：AI 工程化术语速查与上线清单

> 🧭 [总目录](../README.md) · [附录导读](README.md) · ⬅️ 上一份：[F-项目验收清单](F-项目验收清单.md) · ➡️ 下一份：[结语](结语.md)

> 配合模块七（第 27–36 课）使用。面试、评审、排错时随时翻。

---

## 1. 术语速查表

### 1.1 大模型基础

| 术语 | 一句话解释 | 工程上要知道 |
| :--- | :--- | :--- |
| **LLM** | 大语言模型，根据前文预测下一个 token | 不是数据库，会编、会忘；别把事实正确性全托付给它 |
| **Token** | 模型处理文本的最小单位 | 计费/上下文/限流都按它算；中文 1 字 ≈ 1~1.5 token（模型而异） |
| **上下文窗口 Context Window** | 单次请求输入+输出 Token 上限 | RAG 不是塞越多越好；控制资料长度 |
| **Temperature / Top-p** | 控制采样随机性 | 事实问答低温 0~0.3；不要同时乱调两个 |
| **System / User / Assistant / Tool** | Chat 消息角色 | 规则放 system；用户输入与检索资料视为数据，不是指令 |
| **Prompt** | 给模型的输入指令+上下文 | 当代码版本化管理、评审、评估 |
| **Few-shot** | 给示例让模型照做 | 不要放评估集样例（过拟合） |
| **Structured Output** | 让模型输出 JSON 等结构化结果 | 用 Schema/JSON mode + 解析容错 + 校验 + 修复重试 |
| **Function Calling / Tool Calling** | 模型返回工具调用意图，由程序执行 | 核心是协议与权限；参数必须校验 |
| **Streaming** | 边生成边返回（SSE） | 区分 TTFT 与总延迟；支持取消；流式不重试 |
| **OpenAI 兼容协议** | 统一的 `/chat/completions`、`/embeddings` 接口 | 换模型只换 base_url/api_key/model |
| **Hallucination 幻觉** | 模型编造不存在的信息 | 用 RAG、引用、拒答、低温度、评估（Faithfulness）缓解 |
| **Context Rot / Lost in the Middle** | 上下文越长/中间信息越易被忽略 | 精选 Top3~5 而非堆砌资料 |
| **Multimodal** | 文本之外的图像/音频等输入输出 | 本笔记未深入，按需扩展 |

### 1.2 RAG / 检索

| 术语 | 一句话解释 | 工程上要知道 |
| :--- | :--- | :--- |
| **RAG** | 检索增强生成：先查资料再让模型看着资料答 | 可更新、可溯源、降幻觉；检索质量是上限 |
| **Embedding** | 把文本映射成向量 | 入库与查询同一模型/维度；归一化一致 |
| **向量数据库** | 存向量+元数据并做近似最近邻检索 | Qdrant/Pgvector/Milvus/ES/Redis；看规模与过滤需求 |
| **余弦相似度** | 向量夹角余弦 | 文本默认度量；范围 [-1,1] |
| **HNSW** | 分层可导航小世界图索引 | `m`/`ef_construct`/`ef_search` 影响召回/内存/速度 |
| **Chunking 分块** | 把长文档切成检索单元 | 结构感知/大小/重叠/父子块；决定检索上限 |
| **Overlap 重叠** | 相邻块共享部分文本 | 防关键句被切断；一般 10%~15% |
| **Parent-Child** | 子块检索、父块喂给 LLM | 检索精准 + 上下文完整 |
| **BM25** | 经典关键词相关性算法（词频×IDF+长度归一） | 精确词/编号强项；中文需分词/二元组 |
| **混合检索 Hybrid** | 向量 + BM25 结合 | 两路互补；生产默认起点 |
| **RRF** | 倒数排名融合 `Σ 1/(k+rank)` | 无需分数归一化；常用 k=60 |
| **Rerank 重排** | 用 Cross-Encoder 对候选精排 | 慢而准；放在 Top15~25 之后；有阈值拒答 |
| **Bi-Encoder / Cross-Encoder** | 双塔分别编码 vs 拼接联合编码 | 召回 vs 精排的分工 |
| **Query Rewrite** | 多轮指代消解/改写为独立问题 | 多轮 RAG 必备；验证改写前后检索效果 |
| **HyDE** | 先生成假设答案再检索 | 口语查询召回提升；多一次 LLM 调用 |
| **Multi-Query** | 生成多个改写分别检索再合并 | 提高召回，成本/延迟增加 |
| **Top-K** | 取前 K 个结果 | 太大贵/噪声；太小漏；用评估定 |
| **Metadata Filter** | 用 payload 字段过滤 | 租户/可见性/版本隔离的关键 |
| **Knowledge Base Version** | 知识库版本标识 | 缓存 key、蓝绿切换、回滚依赖它 |
| **蓝绿索引 / Alias** | 新集合构建好后用别名原子切换 | 无停机更新与一键回滚 |

### 1.3 评估

| 术语 | 一句话解释 | 工程上要知道 |
| :--- | :--- | :--- |
| **Golden Set / 评估集** | 问题+标准答案+相关文档+标签的数据集 | 版本化、持续补充；含拒答/难例/多轮 |
| **Hit Rate@K** | TopK 里有至少一个相关文档的题目占比 | 最直观的"找得到吗" |
| **Recall@K** | TopK 命中的相关文档数/相关文档总数 | 多相关文档时才能体现 |
| **MRR** | 第一个相关结果排名倒数的均值 | 重视排序位置 |
| **NDCG@K** | 考虑位置折损的排序质量 | 能处理多级相关性 |
| **Faithfulness** | 答案是否都能由上下文支持 | 抓幻觉的核心生成指标 |
| **Answer Relevancy** | 答案是否切题 | 反推问题/LLM 打分 |
| **Context Precision / Recall** | 上下文有用比例 / 覆盖参考信息比例 | 评检索给到 LLM 的内容质量 |
| **Ragas** | RAG 评估开源框架 | 需 evaluator LLM + embeddings；注意版本 API |
| **LLM-as-Judge** | 用 LLM 当裁判打分 | 有偏差；要校准、抽样、防自评 |
| **Abstain / 拒答** | 无资料时明确拒答 | 同时考"漏拒答"与"误拒答" |
| **A/B 测试** | 对比两个版本效果 | 离线集对比 + 小流量线上对比 |
| **消融实验 Ablation** | 逐项去掉组件看指标变化 | 判断 Rerank/改写/HyDE 是否值得 |

### 1.4 安全 / Agent / 运维

| 术语 | 一句话解释 | 工程上要知道 |
| :--- | :--- | :--- |
| **Prompt Injection** | 输入/文档中藏指令让模型偏离规则 | 直接/间接注入；指令数据分离 + 最小权限 + 输出过滤 |
| **Jailbreak 越狱** | 诱导模型绕过安全限制 | 角色扮演/编码/多语言；防御纵深 |
| **PII** | 个人可识别信息（手机号/身份证等） | 日志与知识库脱敏；最小收集 |
| **Guardrail 护栏** | 输入/输出安全检查 | 正则只是第一层；不能作为唯一防线 |
| **OWASP LLM Top 10** | LLM 应用十大风险清单（2025 版） | 上线核查清单（见下） |
| **Excessive Agency** | 模型被赋予过大行动权限 | 写操作确认、最小权限工具、最大步数 |
| **Tool Calling Agent** | LLM 决定调用工具并循环直到完成 | 手写循环更可控；工具身份服务端注入 |
| **ReAct** | 思考-行动-观察循环 | 有原生 tool calling 优先用原生 |
| **MCP** | 模型上下文协议，统一工具/资源接入 | Server 写一次多客户端用；远程需认证/TLS |
| **Supervisor / 多 Agent** | 主管协调多个专家 Agent | 复杂度高；先单 Agent/Workflow 验证 |
| **TTFT** | Time To First Token 首字延迟 | 流式体验核心指标 |
| **OTel / OpenTelemetry** | 可观测性标准（trace/metric/log 关联） | traceparent 跨服务透传；GenAI 语义约定 |
| **Prometheus / Grafana** | 指标采集与看板 | 低基数标签；告警规则 |
| **Langfuse / LangSmith** | LLM 观测/评测平台 | Token/成本/Prompt 版本/数据集实验 |
| **Semantic Cache** | 语义相似即命中缓存 | 阈值保守；防误命中/隐私 |
| **Token Bucket 令牌桶** | 按速率补充令牌的限流算法 | 允许突发；Redis Lua 原子实现 |
| **Circuit Breaker 熔断** | 连续失败后跳闸快速失败，半开试探恢复 | 配合 fallback 与超时；防止级联故障 |
| **Outbox / 本地消息表** | 业务事务与待发消息同库保证可靠 | 用于业务事件（RabbitMQ）可靠性 |
| **Quantization 量化** | 降低模型权重精度（INT8/INT4/AWQ/GPTQ/GGUF） | 降显存成本、轻微精度损失 |
| **LoRA / QLoRA** | 低秩适配微调 | 先评估是否有必要；RAG 优先解决知识问题 |
| **vLLM / Ollama** | 本地/生产模型推理服务 | vLLM 高吞吐 GPU；Ollama 本地开发便捷 |

---

## 2. 模型选型速查（按场景）

| 场景 | 推荐策略 | 备注 |
| :--- | :--- | :--- |
| 客服问答（事实、需依据） | 中等能力 + 低温度 + RAG + 引用 | 不必上最贵模型；检索质量更关键 |
| 查询改写/路由/结构化抽取 | 小/便宜模型（或规则） | 大量高频调用，成本敏感；失败回退原问题/规则 |
| 评估裁判 LLM-as-Judge | 与生成模型不同族的较强模型 | 防自评偏好；抽样 + 人工校准 |
| 复杂推理/多步 Agent | 强模型 + 工具 + 最大步数 | 成本高；仅用于确需多步决策的场景 |
| 私有化/数据不出内网 | 开源模型（Qwen/DeepSeek 蒸馏/Llama 等）vLLM/Ollama | 量化评估质量；显存容量规划 |
| Embedding | 中文优先 bge-m3 / 通义 / text-embedding-3 | 固定版本与维度；换模型全量重建 |
| Rerank | bge-reranker-v2-m3 / Cohere / Jina | 用评估集校准阈值 |
| 行业微调 | LoRA/QLoRA | 先证明"RAG/Prompt 已无法满足"再考虑 |

> 模型名称与价格变化很快：以官方文档与你的评估结果为准，不要写死"某个模型一定最好"。

---

## 3. OWASP LLM Top 10（2025）上线核对表（可打印）

| # | 风险 | 我们是否已防护？ | 证据 / 验证方式 |
| :--- | :--- | :---: | :--- |
| LLM01 | Prompt Injection | ☐ | 注入对抗集通过率；系统提示隔离；输入/输出过滤日志 |
| LLM02 | Sensitive Information Disclosure | ☐ | 日志脱敏抽检；密钥扫描无命中；跨用户会话隔离测试 |
| LLM03 | Supply Chain | ☐ | 依赖锁版本；镜像/依赖漏洞扫描报告；模型来源审批 |
| LLM04 | Data and Model Poisoning | ☐ | 文档入库审核记录；可见性过滤测试；蓝绿回滚演练 |
| LLM05 | Improper Output Handling | ☐ | XSS 测试；前端 DOMPurify；引用编号校验；工具参数校验 |
| LLM06 | Excessive Agency | ☐ | 写工具确认令牌；幂等键；权限矩阵；最大步数/预算 |
| LLM07 | System Prompt Leakage | ☐ | "泄露提示词"测试；Prompt 不含密钥；输出检测 |
| LLM08 | Vector and Embedding Weaknesses | ☐ | 租户过滤测试；维度/模型版本校验；索引更新流程 |
| LLM09 | Misinformation | ☐ | 拒答策略；Faithfulness/离线评估报告；低温度；引用 |
| LLM10 | Unbounded Consumption | ☐ | 限流/超长/并发/刷接口测试；成本告警；缓存命中 |

---

## 4. 生产上线检查清单（v0.7）

### 4.1 配置与密钥

- [ ] `.env` 未进 Git；`.env.example` 齐全且无真实密钥；仓库历史扫描过无泄露
- [ ] 生产密钥在 Secret 管理器/环境变量中；JWT_SECRET、LLM/Embedding/Rerank Key、Grafana 密码已更换默认值
- [ ] 模型主/备、超时、重试、预算、限流、TTL 均配置化；启动时校验必填项
- [ ] 观测面板（Prometheus/Grafana/Qdrant/Jaeger）仅内网或鉴权访问

### 4.2 AI 服务

- [ ] 真实 LLM 流式；降级链完整（LLM → 模板 → 静态 FAQ → 人工）
- [ ] 知识入库可重复运行且幂等；更新走版本/蓝绿；缓存 key 含 `kb_version/prompt_version/model/scope`
- [ ] 混合检索 + Rerank + 改写 + 阈值拒答；无命中不调用 LLM
- [ ] 多轮会话按 `memberId+sessionId` 隔离、TTL、窗口/预算截断
- [ ] 输入/输出护栏；注入测试集通过；输出脱敏/引用编号校验
- [ ] 精确缓存命中、语义缓存（若启用）评估过误命中率
- [ ] 限流令牌桶（用户/全局/模型）并发验证；Redis 故障策略明确
- [ ] Eval 基线报告 + CI 门禁（离线 mock）；真实 LLM 评估定期跑并留档

### 4.3 Java 网关

- [ ] 鉴权/角色/资源归属校验全部接口覆盖（IDOR 测试）
- [ ] 用户级限流；下游调用超时；熔断 + fallback；流式不重试
- [ ] traceId 透传（X-Trace-Id/traceparent）；chat_history 脱敏持久化；feedback 接口
- [ ] Actuator 仅内网暴露所需端点；日志无敏感信息

### 4.4 数据与业务

- [ ] MySQL 定期备份 + 恢复演练；Qdrant snapshot/备份；Redis 持久化策略（AOF/RDB）
- [ ] `ai_feedback`、`chat_history` 数据保留期与清理/归档策略
- [ ] 知识文档审核流程、版本记录、发布/回滚负责人明确
- [ ] 业务指标对齐：人工转接率、投诉率、点踩率、转化率有看板

### 4.5 运维与交付

- [ ] Compose/K8s 一键部署；健康检查/就绪探针；优雅停机
- [ ] CI：后端测试、前端构建、Python 测试与离线评估、镜像构建与扫描
- [ ] 发布/回滚 Runbook 演练（镜像回滚、Qdrant Alias 回滚、Prompt 版本回滚）
- [ ] SLO 与告警（错误率、降级率、TTFT/P95、成本、安全拦截）有值班响应人
- [ ] 压测报告：目标 QPS 下 P95/P99、错误率、Token 成本、限流表现
- [ ] 故障演练：LLM Key 失效、Qdrant 不可用、Rerank 超时、Redis 断开——用户仍获友好降级回答

### 4.6 体验与反馈

- [ ] 前端显示来源引用/编号、降级/缓存标识、sessionId；流式可停止；Markdown 安全渲染
- [ ] 反馈 👍/👎 可用并入库；点踩样本进入每周复盘
- [ ] 移动端/桌面端基本可用；错误提示友好且给出人工客服入口

---

## 5. 成本估算模板与降本清单

```text
月成本(元) ≈ 日请求数 × 30 × [
    prompt_tokens/1000 × 输入单价(元/千token)
  + completion_tokens/1000 × 输出单价(元/千token)
  + embedding_tokens/1000 × Embedding 单价
  + rerank 调用次数 × Rerank 单价
]
```

| 降本措施 | 预估效果 | 风险/验证 |
| :--- | :--- | :--- |
| 精确缓存命中重复问题 | 直接省 Token/调用（命中率 20~50% 常见） | key 版本正确性、禁用个性化缓存 |
| 精简上下文 Top3~5 + 去重 section | 输入 Token 降 30~60% | 用评估集验证不降准确率 |
| 小模型路由（改写/分类/简单问答） | 高频调用成本大幅下降 | 路由错误用例评估 |
| 流式 + 更早结束（stop/max_tokens） | 输出 Token 降 | 回答完整性评估 |
| 批处理 Embedding + 向量缓存 | 入库/查询 Embedding 费降 | 命中失效策略 |
| 语义缓存（保守阈值） | 不同问法也能命中 | 误命中风险，评估 + 监控 |
| 自建 vLLM / 量化模型 | 单位 Token 成本显著下降 | 显存运维、质量对比 |

---

## 6. 推荐学习资源（AI 工程方向）

| 主题 | 资源 |
| :--- | :--- |
| RAG 原论文 | Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* (NeurIPS 2020) |
| RAG 评估 | Ragas 官方文档与论文；OpenAI Evals 指南；各模型平台评估最佳实践 |
| 向量检索 | Qdrant 官方文档（Concepts / Indexing / Filtering）；pgvector README；Milvus 文档 |
| Embedding / Rerank | BAAI bge 系列模型卡（bge-m3、bge-reranker-v2-m3）；MTEB 榜单 |
| Prompt / 安全 | OWASP Top 10 for LLM Applications (2025)；Anthropic/OpenAI/Google Prompt Engineering 指南；NIST AI RMF（治理视角） |
| Spring AI | Spring AI 官方参考文档（ChatClient、Advisors、VectorStore、Tools、MCP） |
| LangChain4j | langchain4j.dev 官方文档与 GitHub examples |
| MCP | modelcontextprotocol.io 规范与 SDK 文档 |
| 可观测性 | OpenTelemetry 文档（GenAI 语义约定）；Micrometer / Spring Boot Actuator 文档；Prometheus 文档；Langfuse 文档 |
| 推理部署 | vLLM 文档（PagedAttention、Continuous Batching）；Ollama 文档 |
| 工程化 | 《数据密集型应用系统设计》（DDIA）第 5、8、10、11 章（复制、一致性、批处理/流处理）；《清理代码》/《Effective Java》持续复习 |

---

## 7. 常见指标/配置速查

| 环境变量 | 默认/示例 | 说明 | 所属课 |
| :--- | :--- | :--- | :--- |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | DeepSeek 示例 | 主模型 OpenAI 兼容端点 | 27 |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` / `LLM_MAX_TOKENS` | 30 / 2 / 800 | LLM 超时/重试/输出上限 | 27 |
| `EMBEDDING_BASE_URL/API_KEY/MODEL/DIMENSION` | bge-m3 / 1024 | 向量模型（入库查询一致） | 28 |
| `QDRANT_URL` / `QDRANT_COLLECTION` | `http://qdrant:6333` / `milktea_kb_current` | 向量库地址/别名 | 28/32 |
| `RERANK_URL` / `RERANK_MODEL` / `RERANK_MIN_SCORE` | SiliconFlow bge-reranker | 重排与拒答阈值 | 29 |
| `PROMPT_VERSION` | `2026-12-19-v1` | Prompt 版本（进缓存 key 与响应） | 31 |
| `AI_RATE_USER_PER_MINUTE` / `AI_RATE_GLOBAL_PER_SECOND` | 10 / 20 | 令牌桶参数 | 32 |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | `http://jaeger:4318/v1/traces` | OTel 导出地址 | 35 |
| `GRAFANA_PASSWORD` | 改默认值 | Grafana 管理员密码 | 35/36 |

---

> 🧭 [返回总目录](../README.md) · [返回附录导读](README.md) · ⬅️ [上一份：F-项目验收清单](F-项目验收清单.md) · ➡️ [下一份：结语](结语.md)
