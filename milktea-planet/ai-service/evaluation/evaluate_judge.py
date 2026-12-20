"""
LLM-as-Judge 小样本生成质量评估（P1）：
对 dataset 中若干非拒答题，先调用 RAG 服务获得真实回答，再调用评审模型按
faithfulness / relevance / clarity（1~5 分）打分，输出 JSON 报告与摘要。

用法（需配置真实 LLM；OpenCode Go 额度有限，建议只跑小样本）：
  python evaluation/evaluate_judge.py --limit 5 --gate
  python evaluation/evaluate_judge.py --base-url http://localhost:8000 --limit 3 --report evaluation/reports/judge_eval.json
说明：这是轻量 LLM-as-Judge 冒烟，不等同于 Ragas；评分有波动，阈值应保守。
"""

from __future__ import annotations

import argparse
import asyncio
import json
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
from llm_client import LLMClient, LLMConfig, LLMError  # noqa: E402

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


async def run_judge(rows: list[dict], base_url: str, client: LLMClient, limit: int) -> dict:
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
            scores, usage = await judge_one(client, row["question"], row.get("reference_answer", ""),
                                           answer, session_id=f"judge-{run_tag}-{idx}")
            item.update({
                "status": "ok", "rag_latency_s": rag_latency,
                "judge_latency_s": round(time.time() - t1, 2),
                "rag_hit": bool(data.get("hit")), "rag_degraded": bool(data.get("degraded")),
                "scores": scores, "judge_usage": usage, "answer_preview": answer[:160],
            })
        except Exception as e:
            item.update({"status": f"error:{e}", "rag_latency_s": round(time.time() - t0, 2),
                         "judge_latency_s": 0.0, "scores": {}, "error": str(e)})
        results.append(item)

    ok = [r for r in results if r["status"] == "ok"]
    def avg(field: str) -> float:
        return round(sum(r["scores"].get(field, 0) for r in ok) / max(1, len(ok)), 3)

    return {
        "total": len(results),
        "errors": len(results) - len(ok),
        "avg_faithfulness": avg("faithfulness"),
        "avg_relevance": avg("relevance"),
        "avg_clarity": avg("clarity"),
        "avg_rag_latency_s": round(sum(r["rag_latency_s"] for r in ok) / max(1, len(ok)), 2),
        "avg_judge_latency_s": round(sum(r["judge_latency_s"] for r in ok) / max(1, len(ok)), 2),
        "results": results,
    }


async def _amain(args) -> int:
    cfg = LLMConfig.from_env()
    if not cfg.enabled:
        print("[ERROR] 未配置 LLM（LLM_BASE_URL / LLM_API_KEY），无法运行 LLM-as-Judge")
        return 2
    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    sample = [r for r in rows if not r.get("should_abstain")]
    if args.offset > 0:
        sample = sample[args.offset:]
    client = LLMClient(cfg)
    try:
        report = await run_judge(sample, args.base_url, client, args.limit)
    finally:
        await client.aclose()

    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    for r in report["results"]:
        print(f"  {r['id']} status={r['status']} scores={r.get('scores')} rag={r.get('rag_latency_s')}s judge={r.get('judge_latency_s')}s")
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    gate_cfg = load_gate_config(args.gate_config).get("judge", {})
    abs_rules = gate_cfg.get("absolute") or DEFAULT_JUDGE_ABS
    failures = check_absolute(report, abs_rules) if args.gate else []
    gate_passed = (not failures) if args.gate else None
    if args.report and not args.no_summary:
        summary = build_summary("judge_eval", report, gate_passed=gate_passed, failures=failures)
        json_path, md_path = write_summary(summary, args.report)
        print(f"[SUMMARY] {md_path} / {json_path.name}")
    if args.gate:
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print(f"[GATE PASS] faithfulness={report['avg_faithfulness']} relevance={report['avg_relevance']} clarity={report['avg_clarity']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--limit", type=int, default=5, help="小样本条数（推荐 3~5，控制评审成本）")
    parser.add_argument("--offset", type=int, default=0, help="从第 N 条非拒答题开始取")
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "judge_eval.json"))
    parser.add_argument("--gate-config", default=str(ROOT / "evaluation" / "gate_thresholds.json"))
    parser.add_argument("--no-summary", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
