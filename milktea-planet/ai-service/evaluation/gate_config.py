"""门禁阈值配置加载与绝对阈值检查（阈值集中在 gate_thresholds.json）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GATE_CONFIG = ROOT / "evaluation" / "gate_thresholds.json"


def load_gate_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_GATE_CONFIG
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def dig(data: dict, dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def check_absolute(report: dict, absolute: dict[str, float]) -> list[str]:
    """absolute 规则：key 以 _min / _max 结尾，指标名支持点号路径。
    例：{"hit_rate_min": 0.85, "abstain.abstain_recall_min": 0.80}
    """
    failures: list[str] = []
    for rule, threshold in (absolute or {}).items():
        if rule.endswith("_min"):
            metric = rule[:-4]
            val = dig(report, metric)
            if val is None or float(val) < float(threshold):
                failures.append(f"{metric}={val} < {threshold}")
        elif rule.endswith("_max"):
            metric = rule[:-4]
            val = dig(report, metric)
            if val is None or float(val) > float(threshold):
                failures.append(f"{metric}={val} > {threshold}")
    return failures
