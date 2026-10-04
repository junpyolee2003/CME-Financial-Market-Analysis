"""Production Pass B browser acceptance; never invokes research runners."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from services.calendar.taxonomy import TAXONOMY


WEB_URL = os.getenv("PASS_B_WEB_URL", "http://127.0.0.1:3000")
API_URL = os.getenv("PASS_B_API_URL", "http://127.0.0.1:8000")
ARTIFACT_DIR = Path(os.getenv("PASS_B_ARTIFACT_DIR", tempfile.gettempdir()))
ARTIFACT_DIR.mkdir(exist_ok=True, parents=True)


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium"),
            headless=True,
            args=["--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1600, "height": 1100})
        page_errors: list[str] = []
        console_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "console",
            lambda message: console_errors.append(
                f"{message.text} @ {message.location.get('url', '')}"
            )
            if message.type == "error"
            else None,
        )
        if API_URL != "http://127.0.0.1:8000":
            page.route(
                "http://127.0.0.1:8000/**",
                lambda route: route.continue_(
                    url=route.request.url.replace("http://127.0.0.1:8000", API_URL)
                ),
            )

        def open_tool(query: str, heading: str):
            page.get_by_role("button", name="검색 Ctrl+K", exact=True).click()
            box = page.get_by_label("전역 검색어")
            box.fill(query)
            page.locator(".command-palette [role=option]").first.click()
            page.get_by_role("heading", name=heading, exact=True).wait_for()

        def close_tool():
            page.locator(".workstation-drawer").get_by_role(
                "button", name="닫기", exact=True
            ).click()

        page.goto(WEB_URL, wait_until="networkidle", timeout=60_000)
        page.get_by_test_id("macro-hero").wait_for()
        page.wait_for_function(
            "document.querySelector('[data-testid=macro-hero] h1').textContent !== '—'",
            timeout=60_000,
        )
        assert page.get_by_role("navigation", name="주요 작업공간").get_by_role(
            "link"
        ).count() == 3
        assert "신뢰도" in page.get_by_test_id("macro-hero").inner_text()
        assert "T00:" not in page.locator(".system-pills").inner_text()
        page.screenshot(path=str(ARTIFACT_DIR / "passb-macro.png"), full_page=True)

        page.get_by_role("link", name="상품 분석", exact=True).click()
        page.locator(".asset-selector button").filter(has_text="NQ ·").click()
        page.get_by_test_id("interactive-chart").first.wait_for(timeout=60_000)
        source_select = page.get_by_label("차트 데이터 출처")
        source_select.wait_for()
        assert source_select.input_value() == "yahoo"
        assert source_select.locator("option").all_text_contents() == [
            "Yahoo 연속선물 · 최대 이력",
            "Binance TradFi Proxy · 최대 이력 + 실시간",
        ]
        page.get_by_text("Yahoo 차트는 Yahoo가 제공하는 최대 과거 이력 전체", exact=True).wait_for()
        page.get_by_text("단기 예측 구성요소 · 5D / 10D", exact=True).first.wait_for()
        page.get_by_text("중기·월말 벤치마크 · 20D / ME0–ME3", exact=True).first.wait_for()
        page.get_by_label("차트 분할").select_option("2")
        assert page.get_by_test_id("interactive-chart").count() == 2
        page.get_by_label("시간 범위 동기화").check()
        page.get_by_label("크로스헤어 동기화").check()
        page.get_by_text("지표 · 다중 선택 · 매개변수 · 프리셋").first.click()
        page.locator(".indicator-grid label").filter(has_text="SMA").get_by_role(
            "checkbox"
        ).check()
        page.locator(".indicator-grid label").filter(has_text="RSI").get_by_role(
            "checkbox"
        ).check()
        page.get_by_label("SMA 기간").wait_for()
        page.get_by_label("RSI 기간").wait_for()
        page.get_by_label("지표 프리셋 이름").first.fill("브라우저 검증")
        page.get_by_role("button", name="현재 지표 저장", exact=True).first.click()
        page.get_by_role("button", name="브라우저 검증", exact=True).first.wait_for()
        assert page.get_by_role("button", name="1m", exact=True).first.is_disabled()
        page.locator(".asset-selector button").filter(has_text="GC ·").click()
        page.locator(".page-heading h1").filter(has_text="금").wait_for()
        page.screenshot(path=str(ARTIFACT_DIR / "passb-assets.png"), full_page=True)

        page.get_by_role("button", name="관심상품", exact=True).click()
        page.get_by_role("heading", name="관심상품", exact=True).wait_for()
        page.get_by_text("실제 계약 시세는 미연결", exact=False).wait_for()
        close_tool()

        open_tool("알림", "알림")
        page.get_by_text("전체 알림 ON/OFF", exact=True).wait_for()
        page.get_by_label("알림 유형").select_option("PRICE")
        page.get_by_text("Yahoo 보조가격은 대체하지 않습니다", exact=False).wait_for()
        close_tool()

        open_tool("거래 검토서", "거래 검토서")
        for label in ["연구 관점", "실행 준비 상태", "실행 전 반드시 확인할 사항"]:
            page.get_by_role("heading", name=label, exact=True).wait_for()
        close_tool()

        open_tool("시나리오", "시나리오 센터")
        page.get_by_text("인과 확률이 아닙니다", exact=False).wait_for()
        close_tool()

        open_tool("포트폴리오", "포트폴리오")
        page.get_by_text("검증 계약 승수", exact=False).wait_for()
        close_tool()

        open_tool("거래 일지", "거래 일지")
        page.get_by_role("button", name="현재 보이는 맥락을 불변 스냅샷으로 기록").wait_for()
        close_tool()

        open_tool("보고서", "보고서 / 내보내기")
        for label in ["JSON", "Clipboard", "PDF / 인쇄", "PNG 위치 안내"]:
            page.get_by_role("button", name=label, exact=True).wait_for()
        close_tool()

        page.get_by_role("button", name="설정", exact=True).click()
        page.get_by_role("heading", name="설정", exact=True).wait_for()
        page.get_by_text("사용자 설정 v2", exact=True).wait_for()
        page.get_by_role("button", name="프로젝트 로컬 백업", exact=True).click()
        page.get_by_text("백업 완료", exact=False).wait_for(timeout=30_000)
        close_tool()

        page.get_by_role("link", name="이벤트 캘린더", exact=True).click()
        page.get_by_text("일정 종류별 확인 범위 · 전체 합의 분류", exact=True).click()
        page.wait_for_function(
            f"document.querySelectorAll('.coverage-panel tbody tr').length === {len(TAXONOMY)}",
            timeout=60_000,
        )
        assert page.locator(".coverage-panel tbody tr").count() == len(TAXONOMY)
        page.get_by_role("button", name="다음 7일", exact=True).click()
        page.get_by_role("button", name="다음 30일", exact=True).click()
        page.screenshot(path=str(ARTIFACT_DIR / "passb-calendar.png"), full_page=True)

        page.get_by_role("link", name="데이터 상태: 부분 연결", exact=False).click()
        page.get_by_role("heading", name="공급자 상태", exact=True).wait_for()
        page.get_by_text("실제 계약 시세·CME 옵션은 권한 미연결", exact=False).wait_for()
        page.set_viewport_size({"width": 900, "height": 1000})
        page.screenshot(path=str(ARTIFACT_DIR / "passb-status-900.png"), full_page=True)

        assert not page_errors, page_errors
        assert not console_errors, console_errors
        result = {
            "production_browser": "Chromium",
            "viewport_desktop": [1600, 1100],
            "viewport_small_desktop": [900, 1000],
            "primary_workspaces": 3,
            "macro": True,
            "assets_checked": ["NQ", "GC"],
            "multi_chart": True,
            "indicator_preset": True,
            "research_series_watermark": True,
            "forecast_semantic_groups": True,
            "localized_topbar_event": True,
            "watchlist": True,
            "command_palette": True,
            "alerts": True,
            "playbook": True,
            "scenario": True,
            "portfolio": True,
            "journal": True,
            "reports": True,
            "settings_backup": True,
            "calendar_taxonomy_rows": 106,
            "status": True,
            "console_errors": console_errors,
            "page_errors": page_errors,
        }
        (ARTIFACT_DIR / "passb-browser-result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
