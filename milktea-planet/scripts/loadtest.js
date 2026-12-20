// MilkTea Planet k6 轻量压测脚本（P2）
// 用法：
//   k6 run -e BASE_URL=http://localhost scripts/loadtest.js
//   docker run --rm -i grafana/k6 run -e BASE_URL=http://host.docker.internal scripts/loadtest.js < scripts/loadtest.js
// 说明：
// - browse 场景压公开的饮品列表（Nginx → Java → MySQL/Redis）；
// - ai_chat 场景默认 3 次/分钟（低于网关 10 次/分钟限流），会命中真实 LLM 或答案缓存，注意 OpenCode Go 额度；
// - 可通过环境变量调整：AI_RATE_PER_MINUTE、AI_DURATION、AI_MAX_VUS、MEMBER_PHONE、MEMBER_PASSWORD。

import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = __ENV.BASE_URL || 'http://localhost';
const PHONE = __ENV.MEMBER_PHONE || '13800000001';
const PASSWORD = __ENV.MEMBER_PASSWORD || '123456';

export const options = {
  scenarios: {
    browse: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '5s', target: 5 },
        { duration: '15s', target: 5 },
        { duration: '5s', target: 0 },
      ],
      exec: 'browse',
    },
    ai_chat: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.AI_RATE_PER_MINUTE || 3),
      timeUnit: '1m',
      duration: __ENV.AI_DURATION || '30s',
      preAllocatedVUs: 1,
      maxVUs: Number(__ENV.AI_MAX_VUS || 2),
      startTime: '5s',
      exec: 'aiChat',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.05'],
    'http_req_duration{scenario:browse}': ['p(95)<800'],
    'http_req_duration{scenario:ai_chat}': ['p(95)<20000'],
  },
};

export function setup() {
  const res = http.post(
    `${BASE}/api/auth/login`,
    JSON.stringify({ phone: PHONE, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  check(res, { 'login 200': (r) => r.status === 200 });
  let token = '';
  try {
    token = res.json('data.token') || '';
  } catch (e) {
    token = '';
  }
  if (!token) {
    throw new Error(`login failed: status=${res.status} body=${res.body}`);
  }
  return { token };
}

export function browse() {
  const res = http.get(`${BASE}/api/drinks`);
  check(res, {
    'drinks 200': (r) => r.status === 200 && r.json('code') === 200,
  });
  sleep(1);
}

export function aiChat(data) {
  const res = http.post(
    `${BASE}/api/ai/chat`,
    JSON.stringify({
      question: '会员积分怎么算？',
      sessionId: `k6-${__VU}-${__ITER}`,
    }),
    {
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${data.token}`,
      },
      timeout: '25s',
    }
  );
  check(res, {
    'ai chat 200': (r) => {
      try {
        return r.status === 200 && r.json('code') === 200;
      } catch (e) {
        return false;
      }
    },
  });
  sleep(1);
}
