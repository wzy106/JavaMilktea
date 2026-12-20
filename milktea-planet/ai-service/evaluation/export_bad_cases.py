"""
线上坏例导出（P1 反馈闭环）：
从 MySQL `ai_feedback`（点踩）与 `chat_history`（降级 / 未命中）导出待标注候选到
`evaluation/candidates/bad_cases.jsonl`（已 .gitignore，避免提交用户数据）。
候选格式带 needs_review=true，人工补全 reference_answer / relevant_doc_ids / category /
difficulty / should_abstain 后再合并进 dataset.jsonl，并重跑评估基线。

用法（在 milktea-planet 目录下，需要 Docker mysql 容器运行）：
  python ai-service/evaluation/export_bad_cases.py                        # 仅导出最近 30 天点踩
  python ai-service/evaluation/export_bad_cases.py --include-degraded     # 额外导出降级回答
  python ai-service/evaluation/export_bad_cases.py --include-miss --days 7 --limit 50
  python ai-service/evaluation/export_bad_cases.py --all --output ai-service/evaluation/candidates/bad_cases.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # ai-service/
PROJECT_ROOT = ROOT.parent                          # milktea-planet/


def normalize_question(q: str) -> str:
    return re.sub(r"\s+", "", (q or "")).strip().lower()


def load_dataset_questions(path: Path) -> set[str]:
    if not path.exists():
        return set()
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("question"):
            out.add(normalize_question(obj["question"]))
    return out


def _run_mysql_json(query: str, *, database: str, password: str) -> list[dict]:
    cmd = [
        "docker", "compose", "exec", "-T", "mysql", "mysql",
        "-uroot", f"-p{password}", "--default-character-set=utf8mb4",
        "--raw", "-N", "-B", database, "-e", query,
    ]
    proc = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True,
                          encoding="utf-8", check=True)
    rows = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def feedback_query(days: int, limit: int) -> str:
    return f"""
SELECT JSON_OBJECT(
  'feedback_id', f.id,
  'chat_history_id', f.chat_history_id,
  'member_id', f.member_id,
  'rating', f.rating,
  'comment', COALESCE(f.comment, ''),
  'question', h.question,
  'answer', h.answer,
  'hit', h.hit,
  'degraded', h.degraded,
  'created_at', DATE_FORMAT(h.created_at, '%Y-%m-%dT%H:%i:%s')
)
FROM ai_feedback f
JOIN chat_history h ON h.id = f.chat_history_id
WHERE f.rating = -1
  AND h.created_at >= DATE_SUB(NOW(), INTERVAL {int(days)} DAY)
ORDER BY f.id DESC
LIMIT {int(limit)};
""".strip()


def history_query(days: int, limit: int, *, include_degraded: bool, include_miss: bool) -> str | None:
    if not include_degraded and not include_miss:
        return None
    if include_degraded and include_miss:
        cond = "(h.degraded = 1 OR h.hit = 0)"
    elif include_degraded:
        cond = "h.degraded = 1"
    else:
        cond = "h.hit = 0"
    return f"""
SELECT JSON_OBJECT(
  'chat_history_id', h.id,
  'member_id', h.member_id,
  'question', h.question,
  'answer', h.answer,
  'hit', h.hit,
  'degraded', h.degraded,
  'created_at', DATE_FORMAT(h.created_at, '%Y-%m-%dT%H:%i:%s')
)
FROM chat_history h
WHERE h.created_at >= DATE_SUB(NOW(), INTERVAL {int(days)} DAY)
  AND {cond}
  AND NOT EXISTS (
    SELECT 1 FROM ai_feedback f WHERE f.chat_history_id = h.id AND f.rating = -1
  )
ORDER BY h.id DESC
LIMIT {int(limit)};
""".strip()


def _base_candidate(row: dict, source: str, item_id: str) -> dict:
    return {
        "id": item_id,
        "question": row.get("question") or "",
        "reference_answer": "",
        "relevant_doc_ids": [],
        "category": "待标注",
        "difficulty": "medium",
        "should_abstain": None,
        "needs_review": True,
        "source": source,
        "chat_history_id": row.get("chat_history_id"),
        "member_id": row.get("member_id"),
        "original_answer": row.get("answer") or "",
        "original_hit": bool(row.get("hit")),
        "original_degraded": bool(row.get("degraded")),
        "created_at": row.get("created_at"),
    }


def candidate_from_feedback(row: dict) -> dict:
    cand = _base_candidate(row, "online_feedback", f"fb-{row.get('feedback_id')}")
    cand.update({
        "feedback_id": row.get("feedback_id"),
        "rating": row.get("rating", -1),
        "feedback_comment": (row.get("comment") or "").strip(),
    })
    return cand


def candidate_from_history(row: dict, reason: str) -> dict:
    return _base_candidate(row, f"chat_history_{reason}", f"ch-{row.get('chat_history_id')}")


def build_candidates(*, feedback_rows: list[dict], history_rows: list[dict],
                     existing_questions: set[str], include_existing: bool = False,
                     include_degraded: bool = False, include_miss: bool = False) -> tuple[list[dict], dict]:
    stats = {"existing_skipped": 0, "duplicate_skipped": 0}
    seen = set(existing_questions)
    out: list[dict] = []

    def take(cand: dict) -> None:
        norm = normalize_question(cand["question"])
        if not norm:
            stats["existing_skipped"] += 1
            return
        if not include_existing and norm in existing_questions:
            stats["existing_skipped"] += 1
            return
        if norm in seen:
            stats["duplicate_skipped"] += 1
            return
        seen.add(norm)
        out.append(cand)

    for row in feedback_rows:
        take(candidate_from_feedback(row))
    for row in history_rows:
        if row.get("degraded"):
            take(candidate_from_history(row, "degraded"))
        elif not row.get("hit"):
            take(candidate_from_history(row, "miss"))
    return out, stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", default="milktea_planet")
    parser.add_argument("--password", default=os.getenv("MYSQL_ROOT_PASSWORD", "123456"))
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--include-degraded", action="store_true", help="包含 chat_history.degraded=1")
    parser.add_argument("--include-miss", action="store_true", help="包含 chat_history.hit=0")
    parser.add_argument("--all", action="store_true", help="等价于同时包含 degraded 与 miss")
    parser.add_argument("--dataset", default=str(ROOT / "evaluation" / "dataset.jsonl"))
    parser.add_argument("--output", default=str(ROOT / "evaluation" / "candidates" / "bad_cases.jsonl"))
    parser.add_argument("--include-existing", action="store_true", help="不过滤已在 dataset 中的问题")
    args = parser.parse_args()

    include_degraded = args.include_degraded or args.all
    include_miss = args.include_miss or args.all
    existing = load_dataset_questions(Path(args.dataset))

    if not include_degraded and not include_miss:
        # 默认只导出点踩；若显式 --all 才加入历史坏例
        pass

    feedback_rows = _run_mysql_json(feedback_query(args.days, args.limit),
                                    database=args.database, password=args.password)
    history_rows: list[dict] = []
    hq = history_query(args.days, args.limit, include_degraded=include_degraded, include_miss=include_miss)
    if hq:
        history_rows = _run_mysql_json(hq, database=args.database, password=args.password)

    candidates, stats = build_candidates(
        feedback_rows=feedback_rows, history_rows=history_rows,
        existing_questions=existing, include_existing=args.include_existing,
        include_degraded=include_degraded, include_miss=include_miss,
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in candidates),
                   encoding="utf-8")
    print(json.dumps({
        "feedback_rows": len(feedback_rows),
        "history_rows": len(history_rows),
        "exported": len(candidates),
        "existing_skipped": stats["existing_skipped"],
        "duplicate_skipped": stats["duplicate_skipped"],
        "output": str(out),
        "note": "候选仍需人工补全 reference_answer/relevant_doc_ids/category/difficulty/should_abstain 后合并进 dataset.jsonl",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
