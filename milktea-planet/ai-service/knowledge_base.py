"""奶茶星球门店知识库 + 轻量检索器（教学版：中文二元组重合打分，便于理解 RAG 的 Retrieve 环节）"""

import re

KNOWLEDGE_BASE = [
    {
        "id": "KB001",
        "title": "会员积分规则",
        "content": (
            "会员每笔已支付订单按实付金额每满 1 元累计 1 积分，不足 1 元部分不计。"
            "积分可在下单时抵扣，100 积分抵 1 元，单笔订单最多抵扣订单金额的 30%。"
            "积分自获得之日起 12 个月内有效，到期未使用的积分将自动清零。"
            "订单取消或退款后，该订单获得的积分将同步扣回。"
        ),
        "tags": ["会员", "积分", "抵扣", "有效期", "清零"],
    },
    {
        "id": "KB002",
        "title": "优惠券使用规则",
        "content": (
            "每笔订单限用一张优惠券，优惠券不可叠加使用，且不与会员日折扣同时享受。"
            "满 30 元减 5 元券：订单商品金额（不含配送费）满 30 元可用，配送费不参与满减。"
            "优惠券仅在有效期内可用，过期自动失效。整单取消后，未过期的优惠券将在 24 小时内返还到账户。"
        ),
        "tags": ["优惠券", "满减", "叠加", "返还", "有效期"],
    },
    {
        "id": "KB003",
        "title": "配送范围与配送时间",
        "content": (
            "门店配送范围为门店周边 3 公里内，起送价 20 元，基础配送费 5 元。"
            "门店营业时间为每天 9:00 至 22:00，21:30 后停止接单。"
            "正常天气预计 30 至 45 分钟送达；雨雪天气或高峰时段可能延长至 60 分钟送到。"
        ),
        "tags": ["配送", "范围", "距离", "时间", "起送价", "配送费", "营业时间"],
    },
    {
        "id": "KB004",
        "title": "订单取消与退款规则",
        "content": (
            "未支付订单创建 30 分钟后将自动取消并释放库存。"
            "已支付订单在门店开始制作前可申请取消，取消后款项原路退回，预计 1 至 3 个工作日到账。"
            "订单一旦进入制作中或已完成状态，不支持取消。"
            "饮品口感（甜度、冰量）制作完成后不支持退换。"
        ),
        "tags": ["订单", "取消", "退款", "未支付", "制作", "退换"],
    },
    {
        "id": "KB005",
        "title": "甜度与冰量选择",
        "content": (
            "甜度可选：标准糖（100%）、七分糖（70%）、五分糖（50%）、三分糖（30%）、不另外加糖（0%）。"
            "冰量可选：正常冰、少冰、去冰、热饮（部分果茶不支持热饮）。"
            "孕妇、儿童或对咖啡因敏感的用户建议选择低糖或不另外加糖，并可选择无咖啡因饮品。"
        ),
        "tags": ["甜度", "冰量", "糖", "去冰", "热饮", "咖啡因"],
    },
    {
        "id": "KB006",
        "title": "会员等级与会员折扣",
        "content": (
            "会员等级根据近 12 个月累计实付金额确定：普通会员（0 元起）无折扣；"
            "银卡会员（累计满 300 元）享受全场 95 折；金卡会员（累计满 1000 元）享受全场 90 折。"
            "每月 18 日为会员日，会员可额外享受会员日 9 折活动，会员日折扣不可与优惠券叠加。"
        ),
        "tags": ["会员等级", "银卡", "金卡", "折扣", "会员日"],
    },
]

# 中文问句高频词：避免“怎么/多少/可以/请问”这类词制造虚假命中
_STOP_PHRASES = ["怎么", "多少", "可以", "请问", "一下", "什么", "如何", "是否", "我们", "这个", "那个", "时候"]


def _tokenize(text: str) -> set[str]:
    """
    极简分词：英文/数字小写单词 + 中文二元组（bigram）。
    不用中文单字——单字重合度噪声太大（“今天天气”的“天”会误命中“每天”），二元组更能代表连续语义。
    """
    text = text.lower()
    tokens = set(re.findall(r"[a-z0-9]+", text))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _STOP_PHRASES:
                tokens.add(bg)
    return tokens


def retrieve_context(question: str, top_k: int = 2, min_score: float = 0.15) -> list[dict]:
    """
    简化的检索：问题与文档的词元重合覆盖率 + 标签命中加分 + 相关性门槛。
    真实生产环境应使用 Embedding + 向量数据库 + Rerank（见笔记第 25 课第 6 小节升级路径）。
    """
    q_tokens = _tokenize(question)
    if not q_tokens:
        return []

    scored = []
    for doc in KNOWLEDGE_BASE:
        doc_text = doc["title"] + " " + doc["content"] + " " + " ".join(doc["tags"])
        doc_tokens = _tokenize(doc_text)
        overlap = q_tokens & doc_tokens
        if not overlap:
            continue

        coverage = len(overlap) / max(1, len(q_tokens))
        bigram_hits = len(overlap)
        tag_hits = sum(1 for tag in doc["tags"] if tag in question)
        score = coverage + 0.03 * bigram_hits + 0.08 * tag_hits

        # 相关性门槛：只命中 1 个词且没有命中任何标签的文档视为噪声
        if (bigram_hits >= 2 or tag_hits >= 1) and score >= min_score:
            scored.append((score, doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [doc for _, doc in scored[:top_k]]
