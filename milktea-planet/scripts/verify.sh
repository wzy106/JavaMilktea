#!/usr/bin/env bash
# MilkTea Planet 快速验证入口（Loop 1：开发/Agent 内循环，不依赖外部 API Key）
# 用法：scripts/verify.sh
# 步骤：Python 编译 + ingest dry-run + 单测 → Java 单测 → 前端构建 → Compose 配置校验
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

pick_python() {
  if [ -n "${PYTHON_BIN:-}" ]; then echo "$PYTHON_BIN"; return; fi
  if [ -x "$ROOT/ai-service/.venv/Scripts/python.exe" ]; then echo "$ROOT/ai-service/.venv/Scripts/python.exe"; return; fi
  if [ -x "$ROOT/ai-service/.venv/bin/python" ]; then echo "$ROOT/ai-service/.venv/bin/python"; return; fi
  if command -v python3 >/dev/null 2>&1; then echo python3; return; fi
  echo python
}
PY="$(pick_python)"

echo "==> [1/4] Python: compileall + ingest --dry-run + unittest"
cd "$ROOT/ai-service"
"$PY" -m compileall -q \
  ai_service.py llm_client.py prompts.py chunking.py embeddings.py vector_store.py \
  ingest.py retrieval.py bm25_index.py fusion.py rerank.py query_rewrite.py \
  context_builder.py guardrails.py session_store.py cache.py rate_limit.py telemetry.py evaluation
"$PY" ingest.py --dry-run >/dev/null
AI_SESSION_REDIS_ENABLED=false AI_CACHE_REDIS_ENABLED=false AI_REDIS_ENABLED=false AI_RATE_LIMIT_ENABLED=false \
  "$PY" -m unittest discover -s tests

echo "==> [2/4] Java: mvnw test"
cd "$ROOT/backend"
if [ -x ./mvnw ]; then
  ./mvnw -B -q test
else
  sh ./mvnw -B -q test
fi

echo "==> [3/4] Frontend: npm run build"
cd "$ROOT/frontend"
if [ ! -d node_modules ]; then
  npm ci
fi
npm run build

echo "==> [4/4] Compose config validation"
cd "$ROOT"
if command -v docker >/dev/null 2>&1; then
  docker compose config -q
  echo "docker compose config: OK"
else
  echo "skip: docker not found"
fi

echo "✅ verify OK"
