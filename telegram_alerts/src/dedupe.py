"""Decide whether a post repeats a story already seen in the last few minutes.

Two posts are the same story only when their normalized text is similar AND
they carry exactly the same numbers AND both are (or both are not) "actual"
data prints. The number rule keeps "CPI 3.1% expected" and "CPI 3.2% actual"
apart even though token_set_ratio would call them near-identical.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from rapidfuzz import fuzz

from src.models import RawPost, Story

URL = re.compile(r"https?://\S+|t\.me/\S+")
MENTION = re.compile(r"\(?@\w+\)?")
HASHTAG = re.compile(r"#\w+")
CASHTAG_MACRO = re.compile(r"\$macro\b")
CASHTAG = re.compile(r"\$(?=[a-z])")
FJ_SIGNATURE = re.compile(r"\|\s*fj\b")
PREFIX = re.compile(r"^[\W_]*(?:breaking|just in|urgent|update|alert)\s*[:\-–—]\s*")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
PUNCT = re.compile(r"[^\w\s.%+\-]")
DOTS = re.compile(r"(?<!\d)\.+(?!\d)")
SPACES = re.compile(r"\s+")
NUMBER = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?\s?(?:%|bps|bp|k|m|mn|b|bn|t)?(?![a-z])")
ACTUAL = re.compile(r"\bactual\b|\brose\b|\bfell\b|\bcame in\b|\bprints?\b")
MIN_LENGTH_RATIO = 0.6
EXPECT = re.compile(r"\b(?:expected|forecast|consensus|est(?:imate)?|seen at|preview)\b")


def strip_symbols(text: str) -> str:
    # Emoji and pictographs are unicode category "So"/"Sk"; variation selectors are "Mn".
    return "".join(" " if unicodedata.category(ch) in {"So", "Sk", "Cs", "Co"} else ch
                   for ch in text if unicodedata.category(ch) != "Mn")


def normalize(text: str) -> str:
    text = strip_symbols(text).lower()
    text = URL.sub(" ", text)
    text = MENTION.sub(" ", text)
    text = HASHTAG.sub(" ", text)
    text = CASHTAG_MACRO.sub(" ", text)
    text = FJ_SIGNATURE.sub(" ", text)
    text = CASHTAG.sub("", text)
    text = text.replace("*", " ")
    for _ in range(2):  # "BREAKING: JUST IN: ..." carries stacked prefixes
        text = PREFIX.sub("", text)
    text = THOUSANDS.sub("", text)
    text = PUNCT.sub(" ", text)
    text = DOTS.sub(" ", text)
    return SPACES.sub(" ", text).strip()


def _canonical(token: str) -> str:
    token = token.replace(",", "").replace(" ", "")
    match = re.match(r"([-+]?[\d.]+)(.*)", token)
    number, unit = match.group(1), match.group(2)
    unit = {"bp": "bps", "mn": "m", "bn": "b"}.get(unit, unit)
    try:
        value = Decimal(number).normalize()
    except InvalidOperation:
        return token
    return f"{value:f}{unit}"


def extract_numbers(norm: str) -> frozenset[str]:
    return frozenset(_canonical(m.group(0)) for m in NUMBER.finditer(norm))


def is_actual_print(norm: str) -> bool:
    """True for a released figure, False for a preview/expectation headline."""
    return bool(ACTUAL.search(norm)) and not (EXPECT.search(norm) and "actual" not in norm)


class Deduper:
    def __init__(self, window_minutes: int = 10, threshold: int = 88, start_id: int = 1):
        self.window = timedelta(minutes=window_minutes)
        self.threshold = threshold
        self.recent: list[Story] = []
        self._next_id = start_id

    def _expire(self, now) -> None:
        self.recent = [s for s in self.recent if now - s.first.posted_at <= self.window]

    def match(self, post: RawPost, norm: str, numbers: frozenset[str], actual: bool) -> Story | None:
        best, best_score = None, 0.0
        words = len(norm.split())
        for story in self.recent:
            if story.numbers != numbers or story.is_actual != actual:
                continue
            # token_set_ratio scores 100 whenever one text's words are a subset of the other's, so a
            # short quote would merge into a long multi-quote summary. Require comparable lengths.
            other = len(story.norm.split())
            if min(words, other) / max(words, other) < MIN_LENGTH_RATIO:
                continue
            score = fuzz.token_set_ratio(norm, story.norm)
            if score >= self.threshold and score > best_score:
                best, best_score = story, score
        return best

    def process(self, post: RawPost) -> tuple[Story, bool]:
        """Return (story, is_new). A duplicate from a new channel is appended to story.sources;
        story.changed tells the caller whether that happened (a same-channel repost changes nothing)."""
        self._expire(post.posted_at)
        norm = normalize(post.text)
        numbers = extract_numbers(norm)
        actual = is_actual_print(norm)
        existing = self.match(post, norm, numbers, actual) if norm else None
        if existing:
            delay = (post.posted_at - existing.first.posted_at).total_seconds()
            existing.changed = all(channel != post.channel for channel, _ in existing.sources)
            if existing.changed:
                existing.sources.append((post.channel, delay))
            return existing, False
        story = Story(id=self._next_id, first=post, norm=norm, numbers=numbers, is_actual=actual,
                      sources=[(post.channel, 0.0)])
        self._next_id += 1
        self.recent.append(story)
        return story, True
