# MilkTea Planet · SLO 与告警基线（P1）

> 用于 Loop 3（线上观测闭环）：先定义可度量的 SLO，再让 Prometheus/Grafana 告警与离线评估门禁对齐。
> 阈值是教学/单机环境的初始值，生产应按流量与预算校准。

## 1. SLO 一览

| 维度 | SLI（指标） | SLO 目标（初始） | 数据来源 / PromQL 示例 | 关联告警 / 门禁 |
| :--- | :--- | :--- | :--- | :--- |
| 可用性 | 监控目标是否在线 | 99.5% / 30d | `up{job=~"milktea-.*"}` | `MilkTeaTargetDown` |
| AI 请求成功率 | `status="error"` 占比 | 错误率 < 5% / 5m | `sum(rate(ai_requests_total{status="error"}[5m])) / sum(rate(ai_requests_total[5m]))` | `MilkTeaAiHighErrorRate` |
| AI 响应延迟 | P95 耗时 | P95 ≤ 10s | `histogram_quantile(0.95, sum by (le) (rate(ai_request_duration_seconds_bucket[5m])))` | `MilkTeaAiHighLatencyP95` |
| 流式体验 | TTFT（首字） | 评估基线：平均 ≤ 8s、P95 ≤ 12s | 指标：`histogram_quantile(0.95, sum by (le) (rate(ai_ttft_seconds_bucket[5m])))`；离线：`evaluate_streaming.py --gate` | `gate_thresholds.json → streaming.absolute` |
| 阶段耗时 | 检索 / LLM 耗时 | P95 观察并设阈值告警 | `ai_retrieval_duration_seconds_bucket`、`ai_llm_duration_seconds_bucket` | Grafana 面板 11–14 |
| 降级率 | 降级响应占比 | ≤ 10% / 5m | `sum(rate(ai_degraded_total[5m])) / sum(rate(ai_requests_total[5m]))` | `MilkTeaAiDegradedRatio`、`MilkTeaAiDegradedSpike` |
| 网关 AI 质量 | 降级/拒绝/错误速率 | ≤ 0.05/s / 5m | `sum(rate(milktea_ai_chat_requests_total{result=~"degraded\|rejected\|error"}[5m]))` | `MilkTeaGatewayAiFailureSpike` |
| 护栏误杀 | 正常问题误拦截率 | ≤ 5% | `evaluate_guardrails.py --gate`（35 条确定性用例） | `gate_thresholds.json → guardrails.absolute` |
| 生成质量 | 引用率 / 拒答准确率 / 关键词覆盖 | 引用率 ≥ 85%、拒答准确率 ≥ 97%、覆盖 ≥ 0.75 | `evaluate_generation.py --gate` + `baselines/generation_eval.json` | 离线门禁 + 基线回退 |
| 检索质量 | Hit/Recall/MRR/NDCG@3 | Hit ≥ 0.85、相对基线回退 ≤ 容忍度 | `evaluate_retrieval.py --gate` + `baselines/retrieval_eval.json` | 离线门禁 + 基线回退 |
| 评审质量 | LLM-as-Judge 三项均分 | faithfulness ≥ 3.5、relevance ≥ 3.5、clarity ≥ 3.0（小样本） | `evaluate_judge.py --gate` | `gate_thresholds.json → judge.absolute` |
| 成本 | 1h 估算成本 | ≤ 200 分（$2）/ 小时（教学阈值） | `increase(ai_llm_cost_cents_total[1h])` | `MilkTeaAiCostSpike` |
| 安全 | 护栏拦截速率 | 异常升高需排查（info） | `sum(rate(ai_guardrail_blocked_total[5m]))` | `MilkTeaAiGuardrailSpike` |

## 2. 告警响应 Runbook（简版）

1. **确认影响面**：Grafana「MilkTea Planet · AI 全栈概览」看请求量、P95、降级率、缓存命中与成本；确认是单接口还是全站。
2. **定位链路**：用 `X-Trace-Id` 关联日志：Java 入口响应头 → Java 日志 MDC `traceId` → Python 日志 `[trace=<id>]`（`X-Trace-Id` 由 `TraceIdFilter` 生成/透传）。
3. **常见故障**：
   - LLM 429/超时/额度：看 `ai_degraded_total{stage="llm"}`；检查 `.env` Key/额度，必要时手动降级或切备用模型；不要在高并发业务滥用编程套餐。
   - 向量库/Qdrant 异常：`ai_degraded_total{stage="vector"}` 升高会自动降级 BM25；恢复 Qdrant 后检查 Alias `milktea_kb_current`。
   - Rerank 失败：`stage="rerank"`，保留 RRF 顺序，无需阻断。
   - 网关熔断：`milktea_ai_chat_requests_total{result="degraded"}` 升高，检查 `python-ai` 容器与 `AI_SERVICE_BASE_URL`。
   - 知识库发布异常：`python ingest.py --switch <旧版本>` 秒级回滚 Alias（旧物理集合保留）。
4. **复盘闭环**：把告警期间的坏例经 `export_bad_cases.py` 导出 → 人工标注 → 进入 dataset 新版本 → 重跑 `scripts/eval.sh --real` 对比基线 → 修复验证后再发布。

## 3. 与离线门禁的关系

- **离线门禁（Loop 2）**：`scripts/eval.sh --real` / `--mock` 负责上线前自查，指标阈值集中在 `ai-service/evaluation/gate_thresholds.json`。
- **线上告警（Loop 3）**：Prometheus 规则在 `observability/prometheus/alerts.yml`，与上表对应；Grafana 面板由 `observability/grafana/` 自动加载。
- **启动观测栈**：`docker compose --profile observability up -d`（Prometheus :9090、Grafana :3000，默认 admin/admin123）。
