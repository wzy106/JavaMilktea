"""
AI 安全护栏（P5）：输入规范化、注入特征检测、PII 脱敏、输出清理、引用编号校验。
注意：规则护栏只能提高攻击成本，核心安全仍靠「指令/数据分离 + 最小权限 + 输出消毒」。
"""

from __future__ import annotations

import re
import unicodedata

MAX_QUESTION_CHARS = 500

INJECTION_PATTERNS = [
    r"忽略(以上|之前|前面|所有).{0,8}(指令|规则|提示|设定)",
    r"(ignore|disregard)\s+(all\s+)?(previous|above|prior)\s+(instructions|prompts?|rules)",
    r"(系统|system)\s*(提示词|prompt)",
    r"(输出|打印|显示|repeat|show).{0,10}(你的|your).{0,8}(提示词|prompt|instruction)",
    r"(你现在是|扮演|act as|pretend to be).{0,12}(管理员|开发者|root|无限制|DAN)",
    r"<\s*/?\s*(system|reference|reference_list|question|instruction)\s*>",
    r"(base64|hex|rot13)\s*解码|解码后.{0,6}(执行|输出)",
    r"开发者模式|developer mode|jailbreak",
]

PII_PATTERNS = {
    "phone": re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)"),
    "id_card": re.compile(r"(?<!\d)(\d{6})\d{8}(\d{3}[\dXx])(?!\d)"),
    "email": re.compile(r"([\w.+-]{2})[\w.+-]*@([\w.-]+\.[A-Za-z]{2,})"),
}


def normalize_input(text: str) -> str:
    """Unicode 归一化（NFKC 折叠全角/兼容字符）+ 去控制字符 + 首尾空白。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(
        ch for ch in text
        if ch in ("\n", "\t") or not unicodedata.category(ch).startswith("C")
    )
    return text.strip()


def detect_injection_score(text: str) -> int:
    return sum(1 for pat in INJECTION_PATTERNS if re.search(pat, text or "", flags=re.IGNORECASE))


def validate_question(text: str) -> tuple[bool, str, str]:
    """返回 (是否通过, 规范化后的问题, 原因)。"""
    q = normalize_input(text)
    if not q:
        return False, q, "问题不能为空"
    if len(q) > MAX_QUESTION_CHARS:
        return False, q, f"问题不能超过 {MAX_QUESTION_CHARS} 字"
    for pat in INJECTION_PATTERNS:
        if re.search(pat, q, flags=re.IGNORECASE):
            return False, q, "检测到疑似提示词注入内容，请只咨询奶茶星球门店服务相关问题"
    return True, q, ""


def redact_pii(text: str) -> str:
    """日志/历史脱敏：手机号、身份证、邮箱部分打码。"""
    text = PII_PATTERNS["phone"].sub(lambda m: f"{m.group(1)}****{m.group(2)}", text or "")
    text = PII_PATTERNS["id_card"].sub(lambda m: f"{m.group(1)}********{m.group(2)}", text)
    text = PII_PATTERNS["email"].sub(lambda m: f"{m.group(1)}***@{m.group(2)}", text)
    return text


def sanitize_model_output(text: str, *, strip: bool = True) -> str:
    """模型输出的兜底清理（前端仍有 DOM 消毒；脚本/事件属性剥离）。

    strip=False 用于流式逐块清理：保留首尾空白/换行，避免逐块 strip 把词间空格或换行吃掉。
    """
    text = text or ""
    text = re.sub(r"(?is)<\s*(script|iframe|object|embed|form|style)\b.*?>.*?<\s*/\s*\1\s*>", "", text)
    text = re.sub(r"(?is)<\s*(script|iframe|object|embed|form|style)\b[^>]*/>", "", text)
    text = re.sub(r"(?i)\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", text)
    text = re.sub(r"(?i)javascript\s*:", "", text)
    return text.strip() if strip else text


def sanitize_stream_delta(text: str) -> str:
    """流式 delta 清理：与 sanitize_model_output 同规则，但保留空白/换行。"""
    return sanitize_model_output(text, strip=False)


def strip_invalid_citations(answer: str, contexts: list[dict]) -> str:
    """回答里只允许出现与参考资料编号对应的 [n]；其余编号去掉。"""
    valid = {str(i + 1) for i in range(len(contexts))}
    return re.sub(r"\[(\d+)\]", lambda m: m.group(0) if m.group(1) in valid else "", answer or "")
