"""
评估基线对比（Loop 工程中循环的门禁之一）：
除了绝对阈值外，还要求本次评估相对已提交的基线报告无明显回退。

规则约定：
- max_drop: {metric: 允许下降幅度}（指标越高越好，如 hit_rate / citation_rate）
- max_rise: {metric: 允许上升幅度}（指标越低越好，如 false_abstain_rate / degraded_rate）
metric 支持点号路径（如 "abstain.abstain_recall"）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_baseline(path: str | Path | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _dig(data: dict, path: str) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def compare_with_baseline(report: dict, baseline: dict | None, *,
                          max_drop: dict[str, float] | None = None,
                          max_rise: dict[str, float] | None = None,
                          total_mismatch_fails: bool = True) -> dict:
    """返回 {"compared", "lines", "failures", "deltas"}；lines 可直接打印。"""
    max_drop = max_drop or {}
    max_rise = max_rise or {}
    result: dict[str, Any] = {"compared": False, "lines": [], "failures": [], "deltas": {}}
    if baseline is None:
        return result

    if baseline.get("total") != report.get("total"):
        msg = f"基线样本数 {baseline.get('total')} != 当前 {report.get('total')}"
        result["lines"].append(msg)
        if total_mismatch_fails:
            result["failures"].append(msg + "；若评估集已变更请确认后更新 evaluation/baselines/，否则加 --no-baseline")
        return result

    result["compared"] = True
    for metric in sorted(set(max_drop) | set(max_rise)):
        base_val = _dig(baseline, metric)
        cur_val = _dig(report, metric)
        if base_val is None or cur_val is None:
            continue
        delta = round(float(cur_val) - float(base_val), 4)
        result["deltas"][metric] = delta
        if metric in max_drop:
            tol = float(max_drop[metric])
            result["lines"].append(f"{metric}: {base_val} -> {cur_val} (Δ {delta:+.4f}，允许回退 -{tol})")
            if delta < -tol - 1e-9:
                result["failures"].append(f"{metric} 较基线回退 {-delta:.4f} > {tol}")
        if metric in max_rise:
            tol = float(max_rise[metric])
            result["lines"].append(f"{metric}: {base_val} -> {cur_val} (Δ {delta:+.4f}，允许上升 +{tol})")
            if delta > tol + 1e-9:
                result["failures"].append(f"{metric} 较基线上涨 {delta:.4f} > {tol}")
    return result
