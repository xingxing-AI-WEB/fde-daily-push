#!/usr/bin/env python3
"""每日 FDE 简报：用硅基流动生成，再通过 ntfy 推送到手机。"""

from __future__ import annotations

import base64
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import requests

LLM_URL = "https://api.siliconflow.cn/v1/chat/completions"
DEFAULT_MODEL = "Qwen/Qwen2.5-7B-Instruct"
# 可用环境变量 LLM_MODEL 覆盖；没有设置时使用上面的默认模型。
MODEL = os.environ.get("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL

LLM_TIMEOUT_SECONDS = 120
NTFY_TIMEOUT_SECONDS = 30
TEMPERATURE = 0.6
MAX_OUTPUT_TOKENS = 2200
MIN_CHARS = 900
MAX_CHARS = 1200
NTFY_MAX_BYTES = 4000
NTFY_TITLE = "FDE 每日简报"

# 中国没有夏令时，固定 UTC+8 即可；比依赖系统的 tzdata 更稳。
BEIJING_TZ = timezone(timedelta(hours=8))

# 按日期轮换领域，不需要数据库。
PRODUCT_DOMAINS = (
    "电商",
    "社交内容",
    "本地生活",
    "SaaS/企业服务",
    "AI 应用",
    "金融科技",
    "教育",
    "游戏",
    "硬件",
    "开发者工具",
    "物流供应链",
    "文娱",
)

SYSTEM_PROMPT = """你是一名 FDE（Forward Deployed Engineer）每日简报编辑，读者是普通职场人和技术学习者。
请严格按用户给定的结构，写一篇中文 FDE 每日简报。

通用规则：
1. 全部用中文大白话，短句、分块清晰，适合手机阅读。
2. 只使用轻量 Markdown：可以用粗体小标题、短横线、编号和嵌套列表；不要用表格、代码块、长引用。
3. 只依据公开可得且你有把握的信息。严禁编造具体融资额、营收、用户数、内部决策、日期、版本号、链接、star 数或仓库路径。
4. 不确定的内容就写“待核实”，不要用猜测包装成事实。
5. 不要输出 URL，不要寒暄，不要解释你的生成过程。
6. 必须完整保留三个大块和三块里的所有小项，不能省略。
7. 正文总长度必须控制在 900–1200 个字符（含标题、标点和换行），目标约 1050 字；超过 1200 字会被程序截断。"""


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
    return f"""今天是 {today:%Y-%m-%d}（北京时间）。
今日产品领域：{domain}。
最近 7 天已经轮换过的领域：{recent}。

请生成今天的简报。内容必须固定为下面三块，且按这个顺序输出：

**产品分享｜{domain}**
- 产品与痛点：选这个领域里的一个成熟产品，用大白话讲清它是什么、解决谁的什么痛点。
- 演变：写 3–5 个关键节点，覆盖起步、转折、扩张、今天（不必每条都写年份，禁止编造具体日期）。
- 业务架构：怎么转起来、靠什么收入/成本、关键闭环是什么。
- 技术架构（每条末尾必须标【公开事实】、【合理推断】或【待核实】）：
  - 客户端/后端：……
  - 数据：……
  - 基础设施：……
  - 算法/AI：……
- 营销：分别讲冷启动、增长渠道、留存、商业化；公开信息不足就写“待核实”。

**技术分享**
- 技术干货：用大白话讲一个 IT/软件/工程知识点，必须包含生活类比和“一句话结论”。
- GitHub 项目：推荐 1 个适合 FDE 或学习者的开源项目；说明解决什么问题、能学什么、先看什么。没有把握的 star 数、仓库路径写“待核实”，不要编造。
- 工作流：讲一个团队或个人用大模型/AI 搭建工作流的案例；必须写清痛点、输入→AI 处理→人工复核→输出、成果、可迁移点。没有公开成果数据就写“待核实”。

**AI 圈新闻**
（基于已有公开常识，最新数据待核实）
1. …
2. …

硬性要求：
- 产品领域不要和最近 7 天重复；上面已经给出禁用领域。
- 技术架构的每一条都必须带事实标签，不能漏。
- 产品、技术、新闻三个大块都必须完整出现。
- 新闻写 2 条，每条包括“发生了什么、为什么重要、对 FDE 或普通使用者意味着什么”。
- 不写具体日期、版本号、链接、融资金额、营收、用户数；不确定就写“待核实”。
- 全文只输出这份简报，不要前言、不要总结、不要额外解释。
- 全文 900–1200 个字符；建议分配：产品分享约 420–520 字，技术分享约 280–360 字，AI 圈新闻约 200–260 字。"""


def normalize_content(text: str) -> str:
    """去掉推理标签和意外包上的 Markdown 代码围栏。"""
    text = re.sub(r"\x3cthink\x3e.*?\x3c/think\x3e", "", text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    return text


def call_siliconflow(api_key: str, user_prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": TEMPERATURE,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }

    print(f"正在调用硅基流动（模型：{MODEL}）……")
    try:
        response = requests.post(
            LLM_URL,
            headers=headers,
            json=payload,
            timeout=LLM_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        print(f"硅基流动网络请求失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if response.status_code != 200:
        print(
            f"硅基流动请求失败，HTTP 状态码：{response.status_code}",
            file=sys.stderr,
        )
        print(
            f"响应文本（最多显示 500 字符）：{response.text[:500]}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    try:
        data = response.json()
    except ValueError:
        print("硅基流动返回的不是合法 JSON。", file=sys.stderr)
        print(
            f"原始响应（前 500 字符）：{response.text[:500]}",
            file=sys.stderr,
        )
        raise

    try:
        choice = data["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        print(
            "硅基流动响应结构异常，缺少 choices[0].message.content。",
            file=sys.stderr,
        )
        print(
            f"响应文本（最多显示 500 字符）：{response.text[:500]}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    if not isinstance(content, str) or not content.strip():
        print("硅基流动返回了空内容。", file=sys.stderr)
        print(
            f"响应文本（最多显示 500 字符）：{response.text[:500]}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    if choice.get("finish_reason") == "length":
        print("警告：模型输出达到 token 上限，内容可能被截断。", file=sys.stderr)

    return normalize_content(content)


def clip_text(text: str, limit: int) -> str:
    """确保正文不超过指定字符数，尽量在换行或句号处截断。"""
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


def split_by_utf8_bytes(text: str, max_bytes: int) -> list[str]:
    """按 UTF-8 字节数安全拆分正文，优先在换行处切。"""
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]

    parts: list[str] = []
    remaining = text
    while remaining:
        if len(remaining.encode("utf-8")) <= max_bytes:
            parts.append(remaining)
            break

        # 二分查找：按字符切片，但保证编码后的字节数不超过 max_bytes。
        low, high = 0, len(remaining)
        while low < high:
            middle = (low + high + 1) // 2
            if len(remaining[:middle].encode("utf-8")) <= max_bytes:
                low = middle
            else:
                high = middle - 1

        cut_length = max(1, low)
        prefix = remaining[:cut_length]
        newline = prefix.rfind("\n")
        if newline >= cut_length // 2:
            cut_length = newline + 1

        part = remaining[:cut_length].rstrip()
        if part:
            parts.append(part)
        remaining = remaining[cut_length:].lstrip()

    return parts


def encode_rfc2047(value: str) -> str:
    """HTTP 头只安全支持 ASCII；用 RFC 2047 编码，ntfy 会自动解码。"""
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return f"=?UTF-8?B?{encoded}?="


def push_to_ntfy(topic: str, content: str) -> None:
    parts = split_by_utf8_bytes(content, NTFY_MAX_BYTES)
    if len(parts) > 1:
        print(
            f"正文的 UTF-8 长度超过 {NTFY_MAX_BYTES} 字节，"
            f"已拆成 {len(parts)} 段发送。"
        )

    headers = {
        "Title": encode_rfc2047(NTFY_TITLE),
        "Markdown": "yes",
        "Priority": "default",
        "Tags": "memo",
        "Content-Type": "text/plain; charset=utf-8",
    }

    for index, part in enumerate(parts, start=1):
        try:
            response = requests.post(
                f"https://ntfy.sh/{topic}",
                headers=headers,
                data=part.encode("utf-8"),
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

        if len(parts) > 1:
            print(f"ntfy 第 {index}/{len(parts)} 段推送成功（HTTP {response.status_code}）。")
        else:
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
    api_key = read_env("SILICONFLOW_API_KEY")

    today = beijing_now.date()
    domain, recent_domains = pick_product_domain(today)
    print(f"今日轮换领域：{domain}")
    print(f"最近 7 天已轮换领域：{'、'.join(recent_domains)}")

    user_prompt = build_user_prompt(today, domain, recent_domains)
    content = call_siliconflow(api_key, user_prompt)
    content = clip_text(content, MAX_CHARS)

    if len(content) < MIN_CHARS:
        print(
            f"警告：简报只有 {len(content)} 字，低于建议下限 {MIN_CHARS} 字；"
            "这可能是模型没有按要求展开，仍会继续推送。",
            file=sys.stderr,
        )

    content_bytes = len(content.encode("utf-8"))
    print(f"简报长度：{len(content)} 字，{content_bytes} 字节。")

    push_to_ntfy(topic, content)
    print("推送完成")


if __name__ == "__main__":
    main()
