"""
流式（SSE）体验评估（P1）：测量 TTFT（首字/首事件时间）、总耗时、done 率、降级率、引用率。
调用 Python RAG 流式接口 POST /api/rag/chat/stream（默认 http://localhost:8000）。
用法：
  python evaluation/evaluate_streaming.py --gate --limit 4
  python evaluation/evaluate_streaming.py --base-url http://127.0.0.1:18000 --gate --limit 4
默认从 dataset 取前 N 条非拒答题（真实 LLM 会消耗 Token，mock 模式为毫秒级）。
"""

from __future__ import annotations

import argparse
import json
import math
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

DEFAULT_STREAMING_ABS = {
    "errors_max": 0,
    "done_rate_min": 1.0,
    "avg_ttft_s_max": 8.0,
    "p95_ttft_s_max": 12.0,
    "avg_total_s_max": 20.0,
}


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return ordered[idx]


def stream_once(base_url: str, question: str, user_id: int, session_id: str,
                timeout: float = 90.0) -> dict:
    payload = json.dumps({"question": question, "user_id": user_id, "session_id": session_id},
                         ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/rag/chat/stream",
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        method="POST",
    )
    started = time.perf_counter()
    first_delta = None
    done_at = None
    delta_count = 0
    has_done = False
    has_error = False
    error_msg = ""
    answer_parts: list[str] = []
    degraded = False
    hit = False
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            etype = event.get("type")
            now = time.perf_counter()
            if etype == "delta":
                if first_delta is None:
                    first_delta = now - started
                delta_count += 1
                answer_parts.append(event.get("content", ""))
            elif etype == "done":
                has_done = True
                done_at = now - started
                degraded = bool(event.get("degraded"))
                hit = bool(event.get("hit", True))
                if event.get("answer"):
                    answer_parts = [event["answer"]]
            elif etype == "error":
                has_error = True
                error_msg = str(event.get("message", "stream error"))
    total = done_at if done_at is not None else (time.perf_counter() - started)
    ttft = first_delta if first_delta is not None else total
    answer = "".join(answer_parts)
    return {
        "has_done": has_done,
        "has_error": has_error,
        "error": error_msg,
        "delta_count": delta_count,
        "ttft_s": round(ttft, 3),
        "total_s": round(total, 3),
        "degraded": degraded,
        "hit": hit,
        "has_citation": bool(re.search(r"\[\d+\]", answer)),
        "answer_preview": answer[:100],
    }


def summarize_results(results: list[dict]) -> dict:
    total = len(results)
    ttfts = [r["ttft_s"] for r in results]
    totals = [r["total_s"] for r in results]
    errors = sum(1 for r in results if r.get("error") or not r.get("has_done"))
    return {
        "total": total,
        "errors": errors,
        "done_rate": round(sum(1 for r in results if r.get("has_done")) / max(1, total), 4),
        "delta_rate": round(sum(1 for r in results if r.get("delta_count", 0) > 0) / max(1, total), 4),
        "degraded_rate": round(sum(1 for r in results if r.get("degraded")) / max(1, total), 4),
        "citation_rate": round(sum(1 for r in results if r.get("has_citation")) / max(1, total), 4),
        "avg_ttft_s": round(sum(ttfts) / max(1, total), 3),
        "p95_ttft_s": round(_percentile(ttfts, 0.95), 3),
        "avg_total_s": round(sum(totals) / max(1, total), 3),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--limit", type=int, default=4, help="采样非拒答题数量（真实 LLM 建议 3~5）")
    parser.add_argument("--report", default=str(ROOT / "evaluation" / "reports" / "streaming_eval.json"))
    parser.add_argument("--gate-config", default=str(ROOT / "evaluation" / "gate_thresholds.json"))
    parser.add_argument("--no-summary", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    sample = [r for r in rows if not r.get("should_abstain")][: max(1, args.limit)]
    run_tag = uuid.uuid4().hex[:8]
    results = []
    for idx, row in enumerate(sample):
        try:
            res = stream_once(args.base_url, row["question"], user_id=20000 + idx,
                              session_id=f"stream-{run_tag}-{idx}")
            res["status"] = "ok"
        except Exception as e:
            res = {"status": f"error:{e}", "has_done": False, "has_error": True, "error": str(e),
                   "ttft_s": 0.0, "total_s": 0.0, "delta_count": 0, "degraded": False,
                   "hit": False, "has_citation": False, "answer_preview": ""}
            res["error"] = str(e)
        res.update({"id": row["id"], "question": row["question"]})
        results.append(res)

    report = summarize_results(results)
    summary_view = {k: v for k, v in report.items() if k != "results"}
    print(json.dumps(summary_view, ensure_ascii=False, indent=2))
    for r in results:
        print(f"  {r['id']} done={r.get('has_done')} delta={r.get('delta_count')} "
              f"ttft={r.get('ttft_s')}s total={r.get('total_s')}s degraded={r.get('degraded')}")
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    cfg = load_gate_config(args.gate_config).get("streaming", {})
    abs_rules = cfg.get("absolute") or DEFAULT_STREAMING_ABS
    failures = check_absolute(report, abs_rules) if args.gate else []
    gate_passed = (not failures) if args.gate else None
    if args.report and not args.no_summary:
        summary = build_summary("streaming_eval", report, gate_passed=gate_passed, failures=failures)
        json_path, md_path = write_summary(summary, args.report)
        print(f"[SUMMARY] {md_path} / {json_path.name}")
    if args.gate:
        if failures:
            print("[GATE FAIL] " + "; ".join(failures))
            return 1
        print("[GATE PASS]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
