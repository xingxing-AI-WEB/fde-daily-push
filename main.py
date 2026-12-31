#!/usr/bin/env python3
"""每日 FDE 简报：用 GitHub Models 生成，再通过 ntfy 推到手机。"""

from __future__ import annotations

import base64
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import requests

MODELS_URL = "https://models.github.ai/inference/chat/completions"
# 模型不可用时，只改下面这一行；例如改成 "deepseek/deepseek-r1"。
MODEL = "openai/gpt-4o-mini"

MODELS_TIMEOUT_SECONDS = 90
NTFY_TIMEOUT_SECONDS = 30
MAX_CHARS = 500
NTFY_TITLE = "FDE 每日简报"

# 中国没有夏令时，固定 UTC+8 即可；比依赖系统的 tzdata 更稳。
BEIJING_TZ = timezone(timedelta(hours=8))

# 用日期做确定性轮换，不需要数据库，也尽量不和前几天撞领域。
PRODUCT_DOMAINS = (
    "医疗健康",
    "教育学习",
    "电商零售",
    "物流供应链",
    "金融科技",
    "制造业与工业软件",
    "农业科技",
    "企业协作与办公",
    "内容创作与媒体",
    "开发者工具",
    "出行与交通",
    "智能硬件与物联网",
    "生活服务与本地商业",
    "招聘与人力资源",
)

SYSTEM_PROMPT = """你是一名务实的 FDE（Forward Deployed Engineer）简报编辑。
你的读者是普通职场人和技术学习者，需要用最短时间了解一个产品，以及大模型、AI Agent、软件产品领域的新动态。
写作要求：
1. 用中文大白话，少用术语；必须说清楚“解决什么问题”和“为什么重要”。
2. 只依据你较有把握的公开信息。严禁编造具体日期、融资金额、版本号、链接；不确定的细节直接写“待核实”。
3. 不要输出任何 URL，不要编造官方公告、数据或引语。
4. 只输出简报正文，不要寒暄、解释、免责声明，不要使用代码块或表格。
5. 严格遵守字数上限。"""


def read_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"错误：环境变量 {name} 未设置或为空，请检查仓库 Secret 配置。")
    return value


def validate_topic(topic: str) -> None:
    # ntfy 主题名只允许字母、数字、下划线和短横线，最多 64 个字符。
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", topic):
        raise SystemExit(
            "错误：NTFY_TOPIC 格式不正确。这里只填主题名，不要包含 "
            "https://ntfy.sh/；主题名只能包含字母、数字、下划线和短横线，最长 64 个字符。"
        )


def pick_product_domain(today: date) -> tuple[str, list[str]]:
    """按日期轮换领域，返回今天的领域和此前 7 天的领域。"""
    total = len(PRODUCT_DOMAINS)
    today_index = today.toordinal() % total
    today_domain = PRODUCT_DOMAINS[today_index]
    recent_domains = [
        PRODUCT_DOMAINS[(today.toordinal() - offset) % total] for offset in range(1, 8)
    ]
    return today_domain, recent_domains


def build_user_prompt(today: date, domain: str, recent_domains: list[str]) -> str:
    recent = "、".join(recent_domains)
    return f"""今天是 {today:%Y-%m-%d}（北京时间），请生成今天的 FDE 简报。

内容要求：
1. 每日产品：今天优先讲“{domain}”领域的一个具体产品，尽量避开最近几天已经安排过的领域（{recent}）。讲清它解决什么痛点、为什么能成功。优先选择真实、公开、可核验的产品，避免空泛概念。
2. 技术新闻：挑 2 条近期大模型、AI Agent 或软件产品动态。每条都写清“发生了什么”和“为什么重要”。如果你无法确认时间或细节，请明确写“待核实”，不要编造。
3. 总字数（含标题、标点和换行）不超过 {MAX_CHARS} 字，适合手机通知阅读。
4. 只输出下面的格式，不要加其他内容：

每日 FDE 简报｜{today:%Y-%m-%d}

【每日产品｜{domain}】
产品：……
解决什么痛点：……
为什么能成功：……

【技术新闻】
1. ……
发生了什么：……
为什么重要：……
2. ……
发生了什么：……
为什么重要：……"""


def call_github_models(token: str, user_prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/vnd.github+json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        # R1 等推理模型会先消耗 token 做推理，留足空间，避免正文被截断。
        "max_tokens": 2048,
    }

    print(f"正在调用 GitHub Models（模型：{MODEL}）……")
    try:
        response = requests.post(
            MODELS_URL,
            headers=headers,
            json=payload,
            timeout=MODELS_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        print(f"GitHub Models 网络请求失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if response.status_code != 200:
        print(
            f"GitHub Models 请求失败，HTTP 状态码：{response.status_code}",
            file=sys.stderr,
        )
        print(f"响应体：{response.text}", file=sys.stderr)
        raise SystemExit(1)

    try:
        data = response.json()
    except ValueError as exc:
        print(f"GitHub Models 返回的不是合法 JSON：{exc}", file=sys.stderr)
        print(f"响应体：{response.text}", file=sys.stderr)
        raise SystemExit(1) from exc

    try:
        choice = data["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        print(
            "GitHub Models 响应结构异常，缺少 choices[0].message.content。",
            file=sys.stderr,
        )
        print(f"响应体：{response.text}", file=sys.stderr)
        raise SystemExit(1) from exc

    if not isinstance(content, str) or not content.strip():
        print("GitHub Models 返回了空内容。", file=sys.stderr)
        print(f"响应体：{response.text}", file=sys.stderr)
        raise SystemExit(1)

    if choice.get("finish_reason") == "length":
        print("警告：模型输出达到 token 上限，内容可能被截断。", file=sys.stderr)

    # 兼容 DeepSeek R1：移除模型可能输出的 think 标签，只保留最终正文。
    return re.sub(r"\x3cthink\x3e.*?\x3c/think\x3e", "", content, flags=re.DOTALL).strip()


def clip_text(text: str, limit: int) -> str:
    """确保通知正文不超过指定字符数，尽量在换行或句号处截断。"""
    if len(text) <= limit:
        return text

    print(f"警告：模型输出 {len(text)} 字，超过 {limit} 字上限，已截断。", file=sys.stderr)
    cut = text[: limit - 1].rstrip()
    for stop in ("\n\n", "\n", "。", "！", "？", "；"):
        position = cut.rfind(stop)
        if position >= int(limit * 0.7):
            cut = cut[: position + len(stop)]
            break
    return cut.rstrip() + "…"


def encode_rfc2047(value: str) -> str:
    """HTTP 头只安全支持 ASCII；用 RFC 2047 编码，ntfy 会自动解码。"""
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return f"=?UTF-8?B?{encoded}?="


def push_to_ntfy(topic: str, content: str) -> None:
    headers = {
        "Title": encode_rfc2047(NTFY_TITLE),
        "Priority": "default",
        "Tags": "memo",
        "Content-Type": "text/plain; charset=utf-8",
    }
    try:
        response = requests.post(
            f"https://ntfy.sh/{topic}",
            headers=headers,
            data=content.encode("utf-8"),
            timeout=NTFY_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        # requests 的异常文本可能带完整 URL；不要把它里面的 topic 打进公开日志。
        safe_error = str(exc).replace(topic, "***")
        print(f"ntfy 网络请求失败：{safe_error}", file=sys.stderr)
        raise SystemExit(1) from exc

    if not 200 <= response.status_code < 300:
        safe_body = response.text.replace(topic, "***")
        print(f"ntfy 推送失败，HTTP 状态码：{response.status_code}", file=sys.stderr)
        print(f"响应体：{safe_body}", file=sys.stderr)
        raise SystemExit(1)

    print(f"ntfy 推送成功（HTTP {response.status_code}）。")


def main() -> None:
    utc_now = datetime.now(timezone.utc)
    beijing_now = utc_now.astimezone(BEIJING_TZ)
    print(
        f"开始时间：{beijing_now:%Y-%m-%d %H:%M:%S}（北京时间）"
        f" / {utc_now:%Y-%m-%d %H:%M:%S} UTC"
    )

    topic = read_env("NTFY_TOPIC")
    validate_topic(topic)
    token = read_env("GITHUB_TOKEN")

    today = beijing_now.date()
    domain, recent_domains = pick_product_domain(today)
    print(f"今日轮换领域：{domain}")

    user_prompt = build_user_prompt(today, domain, recent_domains)
    content = call_github_models(token, user_prompt)
    content = clip_text(content, MAX_CHARS)
    print(f"简报正文长度：{len(content)} 字")

    push_to_ntfy(topic, content)
    print("推送完成")


if __name__ == "__main__":
    main()
