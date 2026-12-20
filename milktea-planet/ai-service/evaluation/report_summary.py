"""评估报告对比摘要：生成 JSON + Markdown 摘要文件（与主报告同目录同名 .summary.*）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SKIP_KEYS = {"results", "by_category", "misses", "failures"}


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            out.update(_flatten(v, key))
    else:
        out[prefix] = value
    return out


def build_summary(kind: str, report: dict, *, gate_passed: bool | None = None,
                  failures: list[str] | None = None,
                  baseline_result: dict | None = None) -> dict:
    metrics = _flatten({k: v for k, v in report.items() if k not in _SKIP_KEYS})
    baseline = None
    if baseline_result is not None:
        baseline = {
            "compared": bool(baseline_result.get("compared")),
            "deltas": baseline_result.get("deltas", {}),
            "lines": baseline_result.get("lines", []),
            "failures": baseline_result.get("failures", []),
        }
    return {
        "kind": kind,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": report.get("total"),
        "gate_passed": gate_passed,
        "failures": failures or [],
        "metrics": metrics,
        "baseline": baseline,
    }


def render_markdown(summary: dict) -> str:
    lines = [
        f"# 评估摘要 · {summary.get('kind')}",
        "",
        f"- 生成时间（UTC）：{summary.get('generated_at')}",
        f"- 样本数：{summary.get('total')}",
        f"- 门禁结果：{('PASS' if summary['gate_passed'] else 'FAIL') if summary.get('gate_passed') is not None else '未执行 --gate'}",
    ]
    failures = summary.get("failures") or []
    if failures:
        lines.append("- 失败项：" + "；".join(str(f) for f in failures))
    else:
        lines.append("- 失败项：无")
    lines += ["", "## 指标", "", "| 指标 | 当前值 |", "| :--- | :--- |"]
    for key in sorted(summary.get("metrics", {})):
        val = summary["metrics"][key]
        if isinstance(val, float):
            val = f"{val:.4f}"
        lines.append(f"| {key} | {val} |")
    baseline = summary.get("baseline")
    lines += ["", "## 基线对比", ""]
    if baseline and baseline.get("compared"):
        lines.append(f"- 基线回退检查：{'通过' if not baseline.get('failures') else '失败'}")
        for line in baseline.get("lines", []):
            lines.append(f"- {line}")
    elif baseline:
        lines.append("- 未执行基线对比（无基线 / 样本数不一致 / --no-baseline）")
    else:
        lines.append("- 未提供基线")
    return "\n".join(lines) + "\n"


def write_summary(summary: dict, report_path: str | Path) -> tuple[Path, Path]:
    report_path = Path(report_path)
    base = report_path.with_suffix("")
    json_path = Path(str(base) + ".summary.json")
    md_path = Path(str(base) + ".summary.md")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(summary), encoding="utf-8")
    return json_path, md_path
