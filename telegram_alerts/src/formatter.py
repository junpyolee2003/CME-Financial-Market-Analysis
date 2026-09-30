"""Build Telegram HTML for an alert. Plain text is cut first and escaped last,
so truncation can never split an HTML entity or tag."""
from __future__ import annotations

import html
import re
from zoneinfo import ZoneInfo

from src.models import Story

TEXT_LIMIT = 4096      # sendMessage / editMessageText
CAPTION_LIMIT = 1024   # sendPhoto caption


# Channel signatures and promo lines that add nothing to an alert.
SIGNATURES = [
    re.compile(r"\s*\|\s*FJ\s*$", re.I),                      # financialjuice
    re.compile(r"\s*\$MACRO\b", re.I),                         # financialjuice / marketfeed tag
    re.compile(r"\s*\.\.\.\s*$"),                                # marketfeed trailer
    re.compile(r"^\s*\(@\w+\)\s*$"),                             # WalterBloomberg "(@WalterBloomberg)"
    re.compile(r"^\s*@WatcherGuru\s*$", re.I),
    re.compile(r"^\s*Follow us @\w+.*$", re.I),                   # Kobeissi promo
]


def clean_display(text: str) -> str:
    lines = []
    for line in text.splitlines():
        for pattern in SIGNATURES:
            line = pattern.sub("", line)
        lines.append(line)
    return "\n".join(lines).strip()


def split_headline(text: str) -> tuple[str, str]:
    lines = [line.strip() for line in clean_display(text).strip().splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return "", ""
    return lines[0], "\n".join(lines[1:])


def _cut(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[: max(0, limit - 1)].rstrip() + "…", True


def sources_line(story: Story) -> str:
    if len(story.sources) < 2:
        return ""
    first = story.sources[0][0]
    others = ", ".join(f"{channel}(+{delay:.0f}s)" for channel, delay in story.sources[1:])
    return f"출처: {first}, {others}"


def render(story: Story, *, latency_s: float | None, tz: str = "Asia/Seoul", body_max: int = 700,
           header: str = "", limit: int = TEXT_LIMIT) -> str:
    post = story.first
    headline, body = split_headline(post.text)
    body, cut = _cut(body, body_max)
    local = post.posted_at.astimezone(ZoneInfo(tz)).strftime("%H:%M:%S KST" if tz == "Asia/Seoul" else "%H:%M:%S %Z")
    meta = f"{post.channel} · {local}"
    if latency_s is not None:
        meta += f" · 지연 {latency_s:.1f}s"
    link = f'<a href="{html.escape(post.link, quote=True)}">원문</a>'

    def assemble(headline_text: str, body_text: str, truncated: bool) -> str:
        parts = []
        if header:
            parts.append(html.escape(header))
        if headline_text:
            parts.append(f"<b>{html.escape(headline_text)}</b>")
        if body_text:
            parts.append(html.escape(body_text) + (f" ({link}에서 계속)" if truncated else ""))
        if story.summary_ko:
            parts.append(f"🇰🇷 {html.escape(story.summary_ko)}")
        parts.append(f"{html.escape(meta)} · {link}")
        extra = sources_line(story)
        if extra:
            parts.append(html.escape(extra))
        return "\n".join(parts)

    message = assemble(headline, body, cut)
    # Very long first lines (rare) or photo captions: shrink until the whole message fits.
    while len(message) > limit:
        overflow = len(message) - limit
        if body:
            body, _ = _cut(body, max(0, len(body) - overflow - 20))
            cut = True
            if not body.strip("…"):
                body = ""
        else:
            headline, _ = _cut(headline, max(20, len(headline) - overflow - 20))
        message = assemble(headline, body, cut)
    return message


def render_bundle(items: list[str], limit: int = TEXT_LIMIT) -> list[str]:
    """Join already-rendered alerts into as few messages as fit under the limit."""
    messages, current = [], ""
    for item in items:
        candidate = item if not current else current + "\n\n—\n\n" + item
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                messages.append(current)
            current = item[:limit]
    if current:
        messages.append(current)
    return messages


def render_catch_up_summary(stories: list[Story], tz: str = "Asia/Seoul", limit: int = TEXT_LIMIT) -> str:
    if not stories:
        return ""
    zone = ZoneInfo(tz)
    first = min(s.first.posted_at for s in stories).astimezone(zone).strftime("%m-%d %H:%M")
    last = max(s.first.posted_at for s in stories).astimezone(zone).strftime("%m-%d %H:%M")
    lines = [f"<b>재시작 중 놓친 글 {len(stories)}건</b> ({first}~{last} KST)"]
    for story in stories:
        headline, _ = split_headline(story.first.text)
        line = f"· {html.escape(_cut(headline, 140)[0])} — {html.escape(story.first.channel)}"
        if len("\n".join(lines + [line])) > limit - 40:
            lines.append(f"· …외 {len(stories) - (len(lines) - 1)}건")
            break
        lines.append(line)
    return "\n".join(lines)
