#!/usr/bin/env python3
"""
故障演练脚本（P2）：验证 python-ai 宕机时的降级链与恢复流程。
步骤：
  1) 检查 java-backend / python-ai 健康，登录拿到 JWT；
  2) 正常调用一次 /api/ai/chat 作为基线；
  3) docker compose stop python-ai；
  4) 调用 /api/ai/chat 应返回 HTTP 200 且 degraded=true（Resilience4j 降级）；
  5) 调用 SSE /api/ai/chat/stream 应收到 type=error 事件（不挂起）；
  6) 无论成功失败都 docker compose start python-ai，等待 /health 恢复；
  7) 再调用 /api/ai/chat 应为 200（恢复）。
用法（在 milktea-planet 目录或任意目录）：
  ai-service/.venv/Scripts/python.exe scripts/fault_drill.py
  python3 scripts/fault_drill.py
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://localhost"
AI_DIRECT = "http://localhost:8000"


def http_json(method: str, path: str, body: dict | None = None, token: str | None = None,
              timeout: float = 60.0) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"message": raw}


def wait_ready(url: str, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1.0)
    return False


def docker_compose(args: list[str]) -> None:
    subprocess.run(["docker", "compose", *args], cwd=str(ROOT), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stream_probe(token: str, timeout: float = 30.0) -> dict:
    qs = urllib.parse.urlencode({"question": "会员积分怎么算？", "sessionId": "fault-drill-stream"})
    req = urllib.request.Request(
        BASE_URL + "/api/ai/chat/stream?" + qs,
        headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
    )
    events = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    events.append(json.loads(payload))
                except json.JSONDecodeError:
                    pass
                if events and events[-1].get("type") in ("done", "error"):
                    break
    return {"events": events}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-baseline", action="store_true", help="跳过正常基线调用（省一次 LLM 调用）")
    args = parser.parse_args()

    print("[1/7] 健康检查")
    if not wait_ready(BASE_URL + "/actuator/health", 10):
        print("  FAIL: java-backend 未就绪")
        return 1
    if not wait_ready(AI_DIRECT + "/health", 10):
        print("  FAIL: python-ai 未就绪，先 docker compose up -d")
        return 1

    status, body = http_json("POST", "/api/auth/login", {"phone": "13800000001", "password": "123456"})
    if status != 200:
        print(f"  FAIL: 登录失败 status={status} body={body}")
        return 1
    token = body["data"]["token"]
    print("  登录成功")

    if not args.skip_baseline:
        print("[2/7] 基线调用 /api/ai/chat")
        status, body = http_json("POST", "/api/ai/chat",
                                 {"question": "会员积分怎么算？", "sessionId": "fault-drill-base"}, token=token)
        if status != 200 or body.get("data", {}).get("code") is None:
            print(f"  FAIL: 基线调用失败 status={status} body={body}")
            return 1
        print(f"  基线 OK：degraded={body['data'].get('degraded')}")
    else:
        print("[2/7] 跳过基线调用")

    stopped = False
    recovery_ok = True
    try:
        print("[3/7] 停止 python-ai")
        docker_compose(["stop", "python-ai"])
        stopped = True
        time.sleep(1)

        print("[4/7] 验证 Java 网关降级（非流式）")
        t0 = time.time()
        status, body = http_json("POST", "/api/ai/chat",
                                 {"question": "会员积分怎么算？", "sessionId": "fault-drill-degraded"},
                                 token=token, timeout=60)
        elapsed = time.time() - t0
        data = body.get("data") or {}
        if status != 200 or not data.get("degraded"):
            print(f"  FAIL: 期望 200+degraded=true，实际 status={status} data={data}")
            return 1
        print(f"  降级 OK：{elapsed:.2f}s，degraded=true，answer={str(data.get('answer'))[:40]}")

        print("[5/7] 验证 SSE 流式返回 error 事件")
        probe = stream_probe(token)
        if not any(e.get("type") == "error" for e in probe["events"]):
            print(f"  FAIL: 未收到 error 事件：{probe['events']}")
            return 1
        print(f"  流式降级 OK：{probe['events']}")
    finally:
        if stopped:
            print("[6/7] 重启 python-ai 并等待恢复")
            docker_compose(["start", "python-ai"])
            recovery_ok = wait_ready(AI_DIRECT + "/health", 60)
            if not recovery_ok:
                print("  FAIL: python-ai 未恢复健康")

    if not recovery_ok:
        return 1
    print("[7/7] 重启后调用 /api/ai/chat 验证恢复")
    status, body = http_json("POST", "/api/ai/chat",
                             {"question": "会员积分怎么算？", "sessionId": "fault-drill-recover"}, token=token)
    if status != 200 or body.get("code") != 200:
        print(f"  FAIL: 恢复后调用失败 status={status} body={body}")
        return 1
    print(f"  恢复 OK：degraded={body.get('data', {}).get('degraded')}")
    print("✅ fault drill OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
