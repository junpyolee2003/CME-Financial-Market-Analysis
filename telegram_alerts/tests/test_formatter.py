from datetime import datetime, timezone

from src.formatter import (CAPTION_LIMIT, TEXT_LIMIT, clean_display, render, render_bundle,
                           render_catch_up_summary, split_headline)
from src.models import RawPost, Story

AT = datetime(2026, 9, 30, 5, 32, 5, tzinfo=timezone.utc)  # 14:32:05 KST


def story(text, channel="marketfeed", sources=None):
    post = RawPost(channel, 42, AT, AT, text)
    return Story(1, post, "", frozenset(), False, sources or [(channel, 0.0)])


def test_layout_matches_spec():
    html = render(story("OPEC+ LIKELY TO STICK WITH PLAN ...\nDelegates say quotas steady."), latency_s=1.84)
    lines = html.splitlines()
    assert lines[0] == "<b>OPEC+ LIKELY TO STICK WITH PLAN</b>"
    assert lines[1] == "Delegates say quotas steady."
    assert lines[2] == 'marketfeed · 14:32:05 KST · 지연 1.8s · <a href="https://t.me/marketfeed/42">원문</a>'


def test_html_is_escaped():
    html = render(story("S&P <500> \"up\""), latency_s=None)
    assert "<b>S&amp;P &lt;500&gt; &quot;up&quot;</b>" in html


def test_body_over_700_chars_is_cut_with_link():
    html = render(story("Headline\n" + "x" * 900), latency_s=0.5)
    body = html.splitlines()[1]
    assert body.count("x") == 699 and "…" in body and "원문</a>에서 계속" in body


def test_never_exceeds_text_limit_even_with_huge_headline():
    html = render(story("H" * 6000 + "\n" + "b" * 6000), latency_s=0.1, body_max=10_000)
    assert len(html) <= TEXT_LIMIT
    assert html.startswith("<b>H") and "원문" in html


def test_caption_limit():
    html = render(story("Headline\n" + "é&" * 2000), latency_s=0.1, limit=CAPTION_LIMIT, body_max=5000)
    assert len(html) <= CAPTION_LIMIT


def test_sources_line_on_duplicate():
    s = story("x", "financialjuice", [("financialjuice", 0.0), ("marketfeed", 14.2), ("WalterBloomberg", 2.0)])
    assert render(s, latency_s=None).splitlines()[-1] == "출처: financialjuice, marketfeed(+14s), WalterBloomberg(+2s)"


def test_channel_signatures_removed_for_display():
    assert clean_display("UK GDP ACTUAL 0.5% $MACRO|FJ") == "UK GDP ACTUAL 0.5%"
    assert clean_display("OIL UP ...") == "OIL UP"
    assert clean_display("MUSK: AI\n(@WalterBloomberg)") == "MUSK: AI"
    assert split_headline("A\n\nFollow us @KobeissiLetter for real time analysis.") == ("A", "")


def test_bundle_splits_under_limit():
    items = ["a" * 3000, "b" * 3000, "c" * 100]
    messages = render_bundle(items)
    assert len(messages) == 2 and all(len(m) <= TEXT_LIMIT for m in messages)
    assert messages[1].startswith("b") and messages[1].endswith("c" * 100)


def test_catch_up_summary_fits_and_counts():
    stories = [story(f"Headline number {i} " + "z" * 100) for i in range(200)]
    html = render_catch_up_summary(stories)
    assert len(html) <= TEXT_LIMIT and "놓친 글 200건" in html
    shown = html.count("\n· Headline")
    assert f"…외 {200 - shown}건" in html
