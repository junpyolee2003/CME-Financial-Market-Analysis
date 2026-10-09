"""Product tags and priority from config/keywords.yaml (+ /kw overrides stored in SQLite)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.config import ROOT

PRODUCTS = ("CL", "NG", "NQ", "GC", "SI")
MACRO = "MACRO"
# Shown in alerts. Commands and config keep the short codes.
LABELS = {"CL": "WTI", "NG": "천연가스", "NQ": "나스닥", "GC": "금", "SI": "은", "MACRO": "매크로"}
URGENT, RELEVANT, OTHER = "urgent", "relevant", "other"
NUMBER = re.compile(r"\d")
URL = re.compile(r"https?://\S+")


def _word_pattern(words: list[str], flags: int) -> re.Pattern | None:
    words = sorted({w for w in words if w}, key=len, reverse=True)
    if not words:
        return None
    # \b fails next to "+" (OPEC+), so use look-arounds on word characters instead.
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in words) + r")(?!\w)", flags)


@dataclass
class Rule:
    name: str
    keywords: list[str]
    case_sensitive: list[str]
    exclude: list[str]

    def compile(self) -> None:
        self._ci = _word_pattern(self.keywords, re.I)
        self._cs = _word_pattern(self.case_sensitive, 0)
        self._ex = _word_pattern(self.exclude, re.I)

    def matches(self, text: str) -> bool:
        if self._ex:
            text = self._ex.sub(" ", text)
        return bool((self._ci and self._ci.search(text)) or (self._cs and self._cs.search(text)))


@dataclass
class Classification:
    tags: list[str]          # products in fixed order, then MACRO
    priority: str

    @property
    def products(self) -> list[str]:
        return [t for t in self.tags if t in PRODUCTS]

    def header(self) -> str:
        return "".join(f"[{LABELS[t]}]" for t in self.tags)


class Classifier:
    def __init__(self, config: dict, overrides: list[tuple[str, str, str]] = ()):
        self.config = config
        self.rules: dict[str, Rule] = {}
        for name in PRODUCTS:
            spec = config["products"][name]
            self.rules[name] = Rule(name, list(spec.get("keywords", [])), list(spec.get("case_sensitive", [])),
                                    list(spec.get("exclude", [])))
        spec = config["macro"]
        self.rules[MACRO] = Rule(MACRO, list(spec.get("keywords", [])), list(spec.get("case_sensitive", [])),
                                 list(spec.get("exclude", [])))
        for product, keyword, action in overrides:
            self.apply_override(product, keyword, action, recompile=False)
        for rule in self.rules.values():
            rule.compile()
        priority = config["priority"]
        self.high_impact = _word_pattern(priority["high_impact"], re.I)
        self.breaking = _word_pattern(priority["breaking"], re.I)
        self.move_words = _word_pattern(priority["move_words"], re.I)

    @classmethod
    def from_file(cls, path: Path | None = None, overrides=()) -> "Classifier":
        config = yaml.safe_load((path or ROOT / "config/keywords.yaml").read_text(encoding="utf-8"))
        return cls(config, overrides)

    def apply_override(self, product: str, keyword: str, action: str, recompile: bool = True) -> None:
        rule = self.rules[product]
        if action == "add":
            if keyword not in rule.keywords:
                rule.keywords.append(keyword)
        elif action == "rm":
            rule.keywords = [k for k in rule.keywords if k.lower() != keyword.lower()]
            rule.case_sensitive = [k for k in rule.case_sensitive if k != keyword]
        else:
            raise ValueError(action)
        if recompile:
            rule.compile()

    def tags(self, text: str) -> list[str]:
        # Link-only posts carry the headline in the URL slug ("us-jobless-claims-to-test-..."):
        # match keywords against the slug with hyphens read as spaces too.
        text = text + " " + " ".join(url.replace("-", " ") for url in URL.findall(text))
        return [name for name in (*PRODUCTS, MACRO) if self.rules[name].matches(text)]

    def classify(self, text: str, *, event_tags=frozenset(), breaking_is_urgent: bool = True) -> Classification:
        """event_tags: tags of calendar events within ±window now (src.events). A post sharing one is urgent."""
        tags = self.tags(text)
        products = [t for t in tags if t in PRODUCTS]
        urgent = (
            (self.high_impact.search(text) and NUMBER.search(text))
            or (breaking_is_urgent and self.breaking.search(text))
            or (products and self.move_words.search(text))
            or set(tags) & set(event_tags)
        )
        if urgent:
            priority = URGENT
        elif tags:
            priority = RELEVANT
        else:
            priority = OTHER
        return Classification(tags, priority)
