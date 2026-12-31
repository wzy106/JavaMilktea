"""
生成质量冒烟评估脚本（P4，教学/CI 用，无需 Ragas 依赖）
调用 RAG HTTP 接口（默认 http://localhost:8000）对 dataset 采样，检查：
  - 拒答正确率（should_abstain 行应 hit=false；普通行应 hit=true）
  - 引用率（答案包含 [1] 等引用编号）
  - 关键信息关键词覆盖率（对 reference_answer 的重要词做粗粒度检查）
  - 降级率、平均耗时
支持数据集里的多轮样本（含 `history` 字段）：先在同一 session 回放历史用户问题，
再发送最终追问并评估其回答（历史轮次耗时不计入最终追问延迟）。
用法：
  python evaluation/evaluate_generation.py --limit 8 --report evaluation/reports/generation_eval.json
选择真实 LLM 时可加 --base-url http://localhost:8000；若只做离线 mock 也要保证服务已启动。
"""

from __future__ import annotations

import argparse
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

from evaluation.baseline import compare_with_baseline, load_baseline  # noqa: E402
from evaluation.gate_config import check_absolute, load_gate_config  # noqa: E402
from evaluation.report_summary import build_summary, write_summary  # noqa: E402

DEFAULT_GENERATION_ABS = {
    "refusal_accuracy_min": 0.80,
    "citation_rate_min": 0.70,
}
GENERATION_MAX_DROP = {
    "refusal_accuracy": 0.05,
    "citation_rate": 0.05,
    "avg_keyword_coverage": 0.05,
}
GENERATION_MAX_RISE = {
    "degraded_rate": 0.05,
}


def _post(base_url: str, question: str, user_id: int, session_id: str, timeout: int = 90) -> dict:
    payload = json.dumps({"question": question, "user_id": user_id, "session_id": session_id},
                         ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/api/rag/chat", data=payload,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _keywords(text: str) -> set[str]:
    """抽取数字/金额/关键中文词（粗粒度；只看是否出现在回答中）"""
    bits = set(re.findall(r"\d+(?:\.\d+)?", text or ""))
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
        for i in range(0, len(run) - 1, 2):
            bits.add(run[i:i + 2])
    return bits


def summarize_results(results: list[dict]) -> dict:
    """汇总生成评估指标（纯函数，便于单测）。

    - 仅 status == "ok" 的样本参与质量指标；error 样本单独计入 total/errors
    - refusal_accuracy 分母为 ok 样本数（error 不再被算作拒答成功）
    - citation_rate 分母仅含 ok 且非拒答（should_abstain 为假）的样本
    """
    ok_rows = [r for r in results if r.get("status") == "ok"]
    answered_rows = [r for r in ok_rows if not r.get("should_abstain")]
    return {
        "total": len(results),
        "ok_total": len(ok_rows),
        "multi_turn_cases": sum(1 for r in results if r.get("multi_turn")),
        "errors": len(results) - len(ok_rows),
        "refusal_accuracy": round(
            sum(1 for r in ok_rows if r.get("refusal_ok")) / max(1, len(ok_rows)), 3),
        "citation_rate": round(
            sum(1 for r in answered_rows if r.get("has_citation")) / max(1, len(answered_rows)), 3),
        "avg_keyword_coverage": round(
            sum(r.get("keyword_coverage", 0.0) for r in ok_rows) / max(1, len(ok_rows)), 3),
        "degraded_rate": round(
            sum(1 for r in ok_rows if r.get("degraded")) / max(1, len(ok_rows)), 3),
        "avg_latency_s": round(
            sum(r.get("latency_s", 0.0) for r in ok_rows) / max(1, len(ok_rows)), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（0=全部）")
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "generation_eval.json"))
    parser.add_argument("--baseline", default=str(ROOT / "evaluation" / "baselines" / "generation_eval.json"))
    parser.add_argument("--no-baseline", action="store_true", help="不做基线回退对比（mock/调试用）")
    parser.add_argument("--gate-config", default=str(ROOT / "evaluation" / "gate_thresholds.json"),
                        help="门禁阈值配置文件（绝对值 + 基线容忍度）")
    parser.add_argument("--no-summary", action="store_true", help="不生成 .summary.json/.md 摘要")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit > 0:
        rows = rows[:args.limit]

    run_tag = uuid.uuid4().hex[:8]     # 避免重复运行复用同一 session 导致历史污染
    results = []
    for idx, row in enumerate(rows):
        user_id = 10000 + idx
        session_id = f"eval-{run_tag}-{idx}"
        history = row.get("history") or []
        status = "ok"
        data = {}
        final_started = None
        try:
            # 多轮样本：先在同一 session 回放历史用户问题（由服务真实生成助手回答并写入会话）
            for turn in history:
                if turn.get("role") == "user" and turn.get("content"):
                    _post(args.base_url, str(turn["content"]), user_id=user_id, session_id=session_id)
            final_started = time.time()
            resp = _post(args.base_url, row["question"], user_id=user_id, session_id=session_id)
            # Python 服务直接返回 ChatResponse；若走 Java 网关则是 Result{code,message,data}，两种都兼容
            data = resp.get("data") if isinstance(resp, dict) and isinstance(resp.get("data"), dict) else (resp or {})
        except Exception as e:
            elapsed = round(time.time() - final_started, 2) if final_started else 0.0
            status = f"error:{e}"
        else:
            elapsed = round(time.time() - final_started, 2)
        answer = data.get("answer") or ""
        hit = bool(data.get("hit"))
        should_abstain = bool(row.get("should_abstain"))
        is_ok = status == "ok"
        # 请求失败的样本不参与拒答判定（否则 error + should_abstain 会被误算为拒答成功）
        refusal_ok = ((not hit) if should_abstain else hit) if is_ok else None
        has_citation = bool(re.search(r"\[\d+\]", answer))
        ref = row.get("reference_answer", "")
        kw = _keywords(ref)
        kw_hit = len([k for k in kw if k in answer]) / len(kw) if kw else 0.0
        results.append({
            "id": row["id"], "question": row["question"], "status": status,
            "hit": hit, "should_abstain": should_abstain, "refusal_ok": refusal_ok,
            "has_citation": has_citation, "keyword_coverage": round(kw_hit, 3),
            "degraded": data.get("degraded"), "degraded_stage": data.get("degraded_stage"),
            "multi_turn": bool(history),
            "latency_s": elapsed, "answer_preview": answer[:120],
        })

    report = summarize_results(results)
    report["results"] = results
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    for r in results:
        print(f"  {r['id']} hit={r['hit']} refusal_ok={r['refusal_ok']} cite={r['has_citation']} "
              f"kw={r['keyword_coverage']} degraded={r['degraded']} {r['latency_s']}s")
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")

    gate_cfg = load_gate_config(args.gate_config).get("generation", {})
    abs_rules = gate_cfg.get("absolute") or DEFAULT_GENERATION_ABS
    max_drop = gate_cfg.get("max_drop") or GENERATION_MAX_DROP
    max_rise = gate_cfg.get("max_rise") or GENERATION_MAX_RISE

    baseline_path = None if (args.no_baseline or args.limit > 0) else args.baseline
    baseline = load_baseline(baseline_path)
    if baseline_path and baseline is None:
        print(f"[BASELINE] 未找到基线文件：{baseline_path}（跳过基线对比）")
    base_res = compare_with_baseline(
        report, baseline, max_drop=max_drop, max_rise=max_rise,
        total_mismatch_fails=args.limit == 0,
    )
    for line in base_res["lines"]:
        print(f"[BASELINE] {line}")

    failures: list[str] = []
    if report["errors"] > 0:
        failures.append(f"errors={report['errors']}")
    gate_passed = None
    if args.gate:
        failures.extend(check_absolute(report, abs_rules))
        failures.extend(base_res["failures"])
        gate_passed = not failures

    if args.report and not args.no_summary:
        summary = build_summary("generation_eval", report, gate_passed=gate_passed,
                                failures=failures, baseline_result=base_res)
        json_path, md_path = write_summary(summary, args.report)
        print(f"[SUMMARY] {md_path} / {json_path.name}")

    if args.gate:
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print("[GATE PASS]" + (" baseline=OK" if base_res["compared"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
