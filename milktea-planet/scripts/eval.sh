#!/usr/bin/env bash
# MilkTea Planet 统一评估入口（Loop 2：中循环）
# 用法：
#   scripts/eval.sh                 # 默认 mock：护栏 + 伪 Embedding 检索 + mock 生成 + mock 流式（不消耗 API）
#   scripts/eval.sh --real          # 真实 OpenCode Go：护栏 + 检索 + 生成 + 流式 + 回写报告/基线对比
#   scripts/eval.sh --mock --retrieval-only
#   scripts/eval.sh --real --retrieval-only --concurrency 4
#   scripts/eval.sh --real --judge  # 额外跑 LLM-as-Judge 小样本（真实 LLM；默认 JUDGE_MODEL）
#   scripts/eval.sh --real --judge --compare-model kimi-k3   # 双评审对比（主评审 + 第二评审）
# 范围参数：--retrieval-only | --generation-only | --streaming-only | --guardrails-only
# 其它：--no-baseline  --concurrency N  --stream-limit N  --judge-limit N  --compare-model MODEL
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="mock"
ONLY="both"
USE_BASELINE=1
RUN_JUDGE=0
CONCURRENCY="${EVAL_CONCURRENCY:-4}"
STREAM_LIMIT="${EVAL_STREAM_LIMIT:-4}"
JUDGE_LIMIT="${EVAL_JUDGE_LIMIT:-5}"
COMPARE_MODEL=""

usage() {
  sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --mock) MODE="mock" ;;
    --real) MODE="real" ;;
    --retrieval-only) ONLY="retrieval" ;;
    --generation-only) ONLY="generation" ;;
    --streaming-only) ONLY="streaming" ;;
    --guardrails-only) ONLY="guardrails" ;;
    --judge) RUN_JUDGE=1 ;;
    --no-baseline) USE_BASELINE=0 ;;
    --concurrency)
      [ $# -ge 2 ] || { echo "--concurrency 需要参数" >&2; exit 2; }
      CONCURRENCY="$2"; shift ;;
    --stream-limit)
      [ $# -ge 2 ] || { echo "--stream-limit 需要参数" >&2; exit 2; }
      STREAM_LIMIT="$2"; shift ;;
    --judge-limit)
      [ $# -ge 2 ] || { echo "--judge-limit 需要参数" >&2; exit 2; }
      JUDGE_LIMIT="$2"; shift ;;
    --compare-model)
      [ $# -ge 2 ] || { echo "--compare-model 需要参数" >&2; exit 2; }
      COMPARE_MODEL="$2"; shift ;;
    --help|-h) usage; exit 0 ;;
    *) echo "未知参数: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

want() { [ "$ONLY" = "both" ] || [ "$ONLY" = "$1" ]; }

pick_python() {
  if [ -n "${PYTHON_BIN:-}" ]; then echo "$PYTHON_BIN"; return; fi
  if [ -x "$ROOT/ai-service/.venv/Scripts/python.exe" ]; then echo "$ROOT/ai-service/.venv/Scripts/python.exe"; return; fi
  if [ -x "$ROOT/ai-service/.venv/bin/python" ]; then echo "$ROOT/ai-service/.venv/bin/python"; return; fi
  if command -v python3 >/dev/null 2>&1; then echo python3; return; fi
  echo python
}

NO_BASE=()
if [ "$USE_BASELINE" = "0" ]; then
  NO_BASE+=(--no-baseline)
fi

copy_real_reports() {
  local base="$1"
  for f in "${base}.json" "${base}.summary.json" "${base}.summary.md"; do
    docker compose cp "python-ai:/app/evaluation/reports/${f}" \
      "$ROOT/ai-service/evaluation/reports/${f}" >/dev/null 2>&1 || true
  done
  echo "[eval] 报告/摘要已回写：ai-service/evaluation/reports/${base}.*"
}

if [ "$MODE" = "mock" ]; then
  PY="$(pick_python)"
  cd "$ROOT/ai-service"
  CACHE_DIR="$ROOT/ai-service/evaluation/.cache"
  mkdir -p "$CACHE_DIR" "$ROOT/ai-service/evaluation/reports"

  # 强制离线：不配置任何大模型/Embedding Key（假向量 + mock 模板答案）
  export LLM_BASE_URL="" LLM_API_KEY="" EMBEDDING_BASE_URL="" EMBEDDING_API_KEY=""
  export AI_SESSION_REDIS_ENABLED=false AI_CACHE_REDIS_ENABLED=false AI_REDIS_ENABLED=false AI_RATE_LIMIT_ENABLED=false
  export QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"

  if want guardrails; then
    echo "==> [mock] 护栏评估（输入拦截/PII/输出清理/引用校验，无外部 API）"
    "$PY" evaluation/evaluate_guardrails.py --gate \
      --report "$CACHE_DIR/mock_guardrail_eval.json" \
      --baseline "$ROOT/ai-service/evaluation/baselines/guardrail_eval.json" \
      ${NO_BASE[@]+"${NO_BASE[@]}"}
  fi

  if want retrieval; then
    QDRANT_READY=0
    for _ in $(seq 1 30); do
      if "$PY" -c "import urllib.request; urllib.request.urlopen('${QDRANT_URL%/}/readyz', timeout=2)" >/dev/null 2>&1; then
        QDRANT_READY=1
        break
      fi
      sleep 1
    done
    if [ "$QDRANT_READY" != "1" ]; then
      echo "[eval] Qdrant 不可用：$QDRANT_URL（已等待 30s）。请先 docker compose up -d qdrant，或改用 --generation-only" >&2
      exit 2
    fi
    echo "==> [mock] 检索评估（伪 Embedding + Qdrant + BM25/RRF，无外部 API）"
    "$PY" evaluation/evaluate_retrieval.py --gate --no-baseline --no-cache \
      --concurrency "$CONCURRENCY" --report "$CACHE_DIR/mock_retrieval_eval.json"
  fi

  if want generation || want streaming; then
    PORT="${EVAL_MOCK_PORT:-18000}"
    LOG="$CACHE_DIR/mock_uvicorn.log"
    echo "==> [mock] 启动临时 mock 服务 127.0.0.1:${PORT}（日志：$LOG）"
    "$PY" -m uvicorn ai_service:app --host 127.0.0.1 --port "$PORT" >"$LOG" 2>&1 &
    SERVER_PID=$!
    cleanup() {
      kill "$SERVER_PID" 2>/dev/null || true
      wait "$SERVER_PID" 2>/dev/null || true
    }
    trap cleanup EXIT
    READY=0
    for _ in $(seq 1 40); do
      if "$PY" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT}/health', timeout=1)" >/dev/null 2>&1; then
        READY=1; break
      fi
      sleep 0.25
    done
    if [ "$READY" != "1" ]; then
      echo "[eval] mock 服务启动失败，日志末尾：" >&2
      tail -20 "$LOG" >&2 || true
      exit 2
    fi
    if want generation; then
      echo "==> [mock] 生成评估（60 条 mock 模板答案，含多轮回放，无外部 API）"
      "$PY" evaluation/evaluate_generation.py --base-url "http://127.0.0.1:${PORT}" \
        --gate --no-baseline --report "$CACHE_DIR/mock_generation_eval.json"
    fi
    if want streaming; then
      echo "==> [mock] 流式 TTFT 评估（${STREAM_LIMIT} 条 mock 流式回答）"
      "$PY" evaluation/evaluate_streaming.py --base-url "http://127.0.0.1:${PORT}" \
        --gate --limit "$STREAM_LIMIT" --report "$CACHE_DIR/mock_streaming_eval.json"
    fi
    cleanup
    trap - EXIT
  fi
  if [ "$RUN_JUDGE" = "1" ]; then
    echo "[eval] mock 模式未配置真实 LLM，跳过 LLM-as-Judge（使用 --real --judge）"
  fi
  echo "✅ mock eval OK（报告位于 ai-service/evaluation/.cache/）"
  exit 0
fi

# ---------- real 模式：在运行中的 python-ai 容器里调用真实 OpenCode Go ----------
cd "$ROOT"
if ! docker compose exec -T python-ai true >/dev/null 2>&1; then
  echo "[eval] python-ai 容器未运行，请先：docker compose up -d" >&2
  exit 2
fi
# 同步最新评估资产（容器内代码需与当前仓库一致，改代码后请重建 python-ai）
docker compose cp "$ROOT/ai-service/evaluation/dataset.jsonl" python-ai:/app/evaluation/dataset.jsonl >/dev/null 2>&1 || true
docker compose cp "$ROOT/ai-service/evaluation/guardrail_cases.jsonl" python-ai:/app/evaluation/guardrail_cases.jsonl >/dev/null 2>&1 || true
docker compose cp "$ROOT/ai-service/evaluation/gate_thresholds.json" python-ai:/app/evaluation/gate_thresholds.json >/dev/null 2>&1 || true
docker compose cp "$ROOT/ai-service/evaluation/baselines" python-ai:/app/evaluation/baselines >/dev/null 2>&1 || true

if want guardrails; then
  echo "==> [real] 护栏评估（确定性，无 LLM 调用）"
  docker compose exec -T python-ai python evaluation/evaluate_guardrails.py --gate \
    --report evaluation/reports/guardrail_eval.json ${NO_BASE[@]+"${NO_BASE[@]}"}
  copy_real_reports guardrail_eval
fi

if want retrieval; then
  echo "==> [real] 检索评估（真实 Embedding + Qdrant + 真实 LLM 改写，并发 ${CONCURRENCY}；首次慢，缓存后毫秒级）"
  # 注意：exec 参数使用容器内相对路径（evaluation/reports/...），避免 Git Bash 把 /tmp 等 POSIX 路径转成 Windows 路径
  docker compose exec -T python-ai python evaluation/evaluate_retrieval.py --gate \
    --concurrency "$CONCURRENCY" --report evaluation/reports/retrieval_eval.json \
    ${NO_BASE[@]+"${NO_BASE[@]}"}
  copy_real_reports retrieval_eval
fi

if want generation; then
  echo "==> [real] 生成评估（60 条真实 LLM，含多轮回放，耗时数分钟）"
  docker compose exec -T python-ai python evaluation/evaluate_generation.py --gate \
    --report evaluation/reports/generation_eval.json ${NO_BASE[@]+"${NO_BASE[@]}"}
  copy_real_reports generation_eval
fi

if want streaming; then
  echo "==> [real] 流式 TTFT 评估（${STREAM_LIMIT} 条真实 LLM 流式，小样本）"
  docker compose exec -T python-ai python evaluation/evaluate_streaming.py \
    --base-url http://127.0.0.1:8000 --gate --limit "$STREAM_LIMIT" \
    --report evaluation/reports/streaming_eval.json
  copy_real_reports streaming_eval
fi

if [ "$RUN_JUDGE" = "1" ]; then
  echo "==> [real] LLM-as-Judge 小样本（${JUDGE_LIMIT} 条，额外消耗 LLM 额度）"
  JUDGE_ARGS=()
  if [ -n "$COMPARE_MODEL" ]; then
    JUDGE_ARGS+=(--compare-model "$COMPARE_MODEL")
  fi
  docker compose exec -T python-ai python evaluation/evaluate_judge.py \
    --base-url http://127.0.0.1:8000 --gate --limit "$JUDGE_LIMIT" \
    --report evaluation/reports/judge_eval.json ${JUDGE_ARGS[@]+"${JUDGE_ARGS[@]}"}
  copy_real_reports judge_eval
fi

echo "✅ real eval OK"
