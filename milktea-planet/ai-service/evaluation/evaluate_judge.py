"""
LLM-as-Judge 小样本生成质量评估（P1 + 2026-12-21 独立 Judge 模型增强）：
对 dataset 中若干非拒答题，先调用 RAG 服务获得真实回答，再调用评审模型按
faithfulness / relevance / clarity（1~5 分）打分，输出 JSON 报告与摘要。

评审模型配置（与生成模型解耦）：
- JUDGE_MODEL：评审模型（例如 glm-5.3 / kimi-k3 / deepseek-v4-pro；都不填时回退 LLM_MODEL）
- JUDGE_BASE_URL / JUDGE_API_KEY：留空时复用 LLM_BASE_URL / LLM_API_KEY
- JUDGE_TEMPERATURE（默认 0）、JUDGE_MAX_TOKENS（默认 800，给推理型模型留足输出空间）
- `--judge-model` 可临时覆盖主评审模型；`--compare-model` 可增加第二评审模型做对比：
  报告额外输出 compare_avg_*、compare_errors 与 judge_agreement（一致率/平均分差）。

用法（需配置真实 LLM；OpenCode Go 额度有限，建议只跑小样本）：
  python evaluation/evaluate_judge.py --limit 5 --gate
  python evaluation/evaluate_judge.py --limit 3 --compare-model kimi-k3 --gate
  python evaluation/evaluate_judge.py --base-url http://localhost:8000 --limit 3 --judge-model glm-5.3
说明：这是轻量 LLM-as-Judge 冒烟，不等同于 Ragas；评分有波动，阈值应保守。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.gate_config import check_absolute, load_gate_config  # noqa: E402
from evaluation.report_summary import build_summary, write_summary  # noqa: E402
from llm_client import LLMClient, LLMConfig  # noqa: E402

JUDGE_PROMPT_VERSION = "judge-2026-12-21-v1"
DEFAULT_JUDGE_ABS = {
    "errors_max": 0,
    "avg_faithfulness_min": 3.5,
    "avg_relevance_min": 3.5,
    "avg_clarity_min": 3.0,
}

JUDGE_SYSTEM = (
    "你是严格但公正的 RAG 回答质量评审。根据问题、参考答案和模型回答，按 1~5 分评估：\n"
    "- faithfulness：回答是否忠实于参考答案与资料，无编造/矛盾；\n"
    "- relevance：是否直接回答了用户问题；\n"
    "- clarity：表达是否清晰、简洁、易于理解。\n"
    "只输出一个 JSON 对象，不要 markdown 代码块或额外解释："
    '{"faithfulness": 1-5, "relevance": 1-5, "clarity": 1-5, "reason": "一句中文理由"}'
)


def build_judge_config(model_override: str | None = None) -> LLMConfig:
    """构造独立评审模型配置：JUDGE_* 优先，未配置时回退到 LLM_*。"""
    base = LLMConfig.from_env()
    model = (model_override or os.getenv("JUDGE_MODEL", "").strip() or base.model)
    try:
        temperature = float(os.getenv("JUDGE_TEMPERATURE", "0") or 0)
    except ValueError:
        temperature = 0.0
    try:
        max_tokens = int(os.getenv("JUDGE_MAX_TOKENS", "800") or 800)
    except ValueError:
        max_tokens = 800
    return LLMConfig(
        base_url=(os.getenv("JUDGE_BASE_URL", "").strip() or base.base_url).rstrip("/"),
        api_key=os.getenv("JUDGE_API_KEY", "").strip() or base.api_key,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_seconds=base.timeout_seconds,
        max_retries=base.max_retries,
        user_agent=base.user_agent,
        session_header=base.session_header,
        stream_include_usage=False,
    )


def parse_judge_json(text: str) -> dict:
    """容错解析评审输出：允许 ```json 代码块或前后有少量说明文字。"""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"评审输出中没有 JSON：{raw[:120]}")
    obj = json.loads(raw[start:end + 1])
    scores = {}
    for key in ("faithfulness", "relevance", "clarity"):
        if key not in obj:
            raise ValueError(f"评审 JSON 缺少字段 {key}")
        scores[key] = max(1, min(5, int(round(float(obj[key])))))
    return {**scores, "reason": str(obj.get("reason", ""))[:200]}


def _rag_post(base_url: str, question: str, user_id: int, session_id: str, timeout: int = 90) -> dict:
    payload = json.dumps({"question": question, "user_id": user_id, "session_id": session_id},
                         ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/api/rag/chat", data=payload,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def judge_one(client: LLMClient, question: str, ref: str, answer: str,
                    session_id: str) -> tuple[dict, dict]:
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": (
            f"【问题】\n{question}\n\n【参考答案】\n{ref}\n\n【模型回答】\n{answer}"
        )},
    ]
    result = await client.chat(messages, session_id=session_id)
    return parse_judge_json(result.text), {
        "prompt_tokens": result.usage.prompt_tokens,
        "completion_tokens": result.usage.completion_tokens,
    }


def compute_agreement(results: list[dict]) -> dict:
    """双评审一致性：按 (faithfulness, relevance, clarity) 三个维度比较两组分数。"""
    fields = ("faithfulness", "relevance", "clarity")
    pairs: list[tuple[str, int, int]] = []
    for r in results:
        a = r.get("scores") or {}
        b = r.get("compare_scores") or {}
        if r.get("status") == "ok" and a and b:
            for f in fields:
                if f in a and f in b:
                    pairs.append((f, int(a[f]), int(b[f])))
    if not pairs:
        return {"compared_pairs": 0, "exact_agreement_rate": 0.0, "mean_abs_diff": 0.0, "by_field": {}}
    exact = sum(1 for _, x, y in pairs if x == y) / len(pairs)
    mean_abs = sum(abs(x - y) for _, x, y in pairs) / len(pairs)
    by_field = {}
    for f in fields:
        fp = [(x, y) for name, x, y in pairs if name == f]
        if fp:
            by_field[f] = {
                "exact_agreement_rate": round(sum(1 for x, y in fp if x == y) / len(fp), 3),
                "mean_abs_diff": round(sum(abs(x - y) for x, y in fp) / len(fp), 3),
            }
    return {
        "compared_pairs": len(pairs),
        "exact_agreement_rate": round(exact, 3),
        "mean_abs_diff": round(mean_abs, 3),
        "by_field": by_field,
    }


async def run_judge(rows: list[dict], base_url: str, judge_client: LLMClient, limit: int, *,
                    compare_client: LLMClient | None = None) -> dict:
    run_tag = uuid.uuid4().hex[:8]
    results = []
    for idx, row in enumerate(rows[:limit]):
        item = {"id": row["id"], "question": row["question"]}
        t0 = time.time()
        try:
            resp = _rag_post(base_url, row["question"], user_id=30000 + idx,
                             session_id=f"judge-rag-{run_tag}-{idx}")
            data = resp.get("data") if isinstance(resp, dict) and isinstance(resp.get("data"), dict) else (resp or {})
            answer = (data.get("answer") or "").strip()
            rag_latency = round(time.time() - t0, 2)
            if not answer:
                raise ValueError("RAG 返回空回答")
            t1 = time.time()
            scores, usage = await judge_one(judge_client, row["question"], row.get("reference_answer", ""),
                                           answer, session_id=f"judge-{run_tag}-{idx}")
            judge_latency = round(time.time() - t1, 2)
            item.update({
                "status": "ok", "rag_latency_s": rag_latency,
                "judge_latency_s": judge_latency,
                "rag_hit": bool(data.get("hit")), "rag_degraded": bool(data.get("degraded")),
                "scores": scores, "judge_usage": usage, "answer_preview": answer[:160],
            })
            if compare_client is not None:
                t2 = time.time()
                try:
                    cscores, cusage = await judge_one(
                        compare_client, row["question"], row.get("reference_answer", ""),
                        answer, session_id=f"judge-cmp-{run_tag}-{idx}")
                    item.update({
                        "compare_scores": cscores, "compare_judge_usage": cusage,
                        "compare_judge_latency_s": round(time.time() - t2, 2),
                    })
                except Exception as ce:
                    item.update({"compare_error": str(ce)[:200],
                                 "compare_judge_latency_s": round(time.time() - t2, 2)})
        except Exception as e:
            item.update({"status": f"error:{e}", "rag_latency_s": round(time.time() - t0, 2),
                         "judge_latency_s": 0.0, "scores": {}, "error": str(e)})
        results.append(item)

    ok = [r for r in results if r["status"] == "ok"]

    def avg(field: str, subset: list[dict] | None = None, score_key: str = "scores") -> float:
        rows_ok = subset if subset is not None else ok
        vals = [r.get(score_key, {}).get(field, 0) for r in rows_ok if r.get(score_key)]
        return round(sum(vals) / max(1, len(vals)), 3)

    report = {
        "total": len(results),
        "errors": len(results) - len(ok),
        "judge_model": judge_client.config.model,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "judge_temperature": judge_client.config.temperature,
        "avg_faithfulness": avg("faithfulness"),
        "avg_relevance": avg("relevance"),
        "avg_clarity": avg("clarity"),
        "avg_rag_latency_s": round(sum(r.get("rag_latency_s", 0) for r in ok) / max(1, len(ok)), 2),
        "avg_judge_latency_s": round(sum(r.get("judge_latency_s", 0) for r in ok) / max(1, len(ok)), 2),
        "results": results,
    }
    if compare_client is not None:
        ok_compare = [r for r in ok if r.get("compare_scores")]
        report.update({
            "compare_judge_model": compare_client.config.model,
            "compare_errors": len(ok) - len(ok_compare),
            "compare_avg_faithfulness": avg("faithfulness", ok_compare, "compare_scores"),
            "compare_avg_relevance": avg("relevance", ok_compare, "compare_scores"),
            "compare_avg_clarity": avg("clarity", ok_compare, "compare_scores"),
            "compare_avg_judge_latency_s": round(
                sum(r.get("compare_judge_latency_s", 0) for r in ok_compare) / max(1, len(ok_compare)), 2),
            "judge_agreement": compute_agreement(results),
        })
    return report


async def _amain(args) -> int:
    base_cfg = LLMConfig.from_env()
    if not base_cfg.enabled:
        print("[ERROR] 未配置 LLM（LLM_BASE_URL / LLM_API_KEY），无法运行 LLM-as-Judge")
        return 2
    judge_cfg = build_judge_config(args.judge_model)
    if not judge_cfg.enabled:
        print("[ERROR] 评审模型未配置（JUDGE_BASE_URL / JUDGE_API_KEY / JUDGE_MODEL）")
        return 2
    compare_cfg = build_judge_config(args.compare_model) if args.compare_model else None
    if compare_cfg is not None and not compare_cfg.enabled:
        print(f"[ERROR] 对比评审模型无法启用：{args.compare_model}")
        return 2

    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    sample = [r for r in rows if not r.get("should_abstain")]
    if args.offset > 0:
        sample = sample[args.offset:]
    judge_client = LLMClient(judge_cfg)
    compare_client = LLMClient(compare_cfg) if compare_cfg else None
    try:
        report = await run_judge(sample, args.base_url, judge_client, args.limit,
                                 compare_client=compare_client)
    finally:
        await judge_client.aclose()
        if compare_client is not None:
            await compare_client.aclose()

    summary_view = {k: v for k, v in report.items() if k != "results"}
    print(json.dumps(summary_view, ensure_ascii=False, indent=2))
    for r in report["results"]:
        extra = ""
        if compare_client is not None:
            extra = f" cmp={r.get('compare_scores')}" if r.get("compare_scores") else f" cmp_error={r.get('compare_error')}"
        print(f"  {r['id']} status={r['status']} scores={r.get('scores')}{extra} "
              f"rag={r.get('rag_latency_s')}s judge={r.get('judge_latency_s')}s")
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    gate_cfg = load_gate_config(args.gate_config).get("judge", {})
    abs_rules = gate_cfg.get("absolute") or DEFAULT_JUDGE_ABS
    failures = check_absolute(report, abs_rules) if args.gate else []
    if compare_client is not None and report.get("compare_errors", 0) > 0:
        failures.append(f"compare_errors={report['compare_errors']}")
    gate_passed = (not failures) if args.gate else None
    if args.report and not args.no_summary:
        summary = build_summary("judge_eval", report, gate_passed=gate_passed, failures=failures)
        json_path, md_path = write_summary(summary, args.report)
        print(f"[SUMMARY] {md_path} / {json_path.name}")
    if args.gate:
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print(f"[GATE PASS] judge_model={judge_client.config.model} "
              f"faithfulness={report['avg_faithfulness']} relevance={report['avg_relevance']} "
              f"clarity={report['avg_clarity']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--limit", type=int, default=5, help="小样本条数（推荐 3~5，控制评审成本）")
    parser.add_argument("--offset", type=int, default=0, help="从第 N 条非拒答题开始取")
    parser.add_argument("--judge-model", default=None,
                        help="主评审模型（覆盖 JUDGE_MODEL；未配置回退 LLM_MODEL）")
    parser.add_argument("--compare-model", default=None,
                        help="第二评审模型（可选；用于双评审一致性对比，如 kimi-k3）")
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "judge_eval.json"))
    parser.add_argument("--gate-config", default=str(ROOT / "evaluation" / "gate_thresholds.json"))
    parser.add_argument("--no-summary", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
