"""Optional production UI acceptance. Requires Playwright and a local Chromium.
Run API with TERMINAL_CORS_ORIGINS matching PASS_A_WEB_URL; run Next production.
No provider keys or external market requests are made by this script.
"""

from playwright.sync_api import sync_playwright
from services.calendar.taxonomy import TAXONOMY
import json
import os
import shutil
import tempfile
from pathlib import Path

WEB_URL = os.getenv("PASS_A_WEB_URL", "http://127.0.0.1:13000")
API_URL = os.getenv("PASS_A_API_URL", "http://127.0.0.1:18000")
ARTIFACT_DIR = Path(os.getenv("PASS_A_ARTIFACT_DIR", tempfile.gettempdir()))
ARTIFACT_DIR.mkdir(exist_ok=True, parents=True)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium"),
            headless=True,
            args=["--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1600, "height": 1100})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(
            "http://127.0.0.1:8000/**",
            lambda route: route.continue_(
                url=route.request.url.replace("http://127.0.0.1:8000", API_URL)
            ),
        )
        page.goto(WEB_URL + "/")
        page.get_by_role("button", name="미국채 10년").wait_for(timeout=60000)
        page.get_by_role("button", name="미국채 10년").click()
        page.locator("canvas").first.wait_for()
        page.screenshot(path=str(ARTIFACT_DIR / "part8_1-macro.png"), full_page=True)
        assert page.locator(".ticker b").filter(has_text="미국채 10년").count() == 1
        page.get_by_role("link", name="상품 분석", exact=True).click()
        page.locator(".asset-selector button").filter(has_text="NQ ·").click()
        page.get_by_role("tab", name="월별 전망", exact=True).click()
        page.locator(".forecast-table tbody tr").first.wait_for(timeout=60000)
        assert page.locator(".forecast-table tbody tr.predictive-row, .forecast-table tbody tr.benchmark-row").count() == 7
        page.wait_for_function(
            "!document.querySelector('.interactive-chart > p').textContent.includes('가용 차트 자료 없음')",
            timeout=30000,
        )
        page.get_by_text("자동 분석 · 표시 설정", exact=True).click()
        chart = page.get_by_test_id("interactive-chart").first
        page.wait_for_function(
            "Number(document.querySelector('[data-support-count]').dataset.supportCount)>0",
            timeout=30000,
        )
        for label, attr in [
            ("자동 지지/저항", "data-support-count"),
            ("자동 추세선", "data-trend-enabled"),
            ("자동 피보나치", "data-fibonacci-count"),
            ("이벤트 마커", "data-events-enabled"),
            ("거래량", "data-volume-enabled"),
        ]:
            control = page.get_by_label(label, exact=True)
            control.check()
            assert chart.get_attribute(attr) not in ["0", "false"]
            control.uncheck()
            assert chart.get_attribute(attr) in ["0", "false"]
            control.check()
        page.get_by_label("자동 수준 라벨", exact=True).check()
        page.locator(".overlay-legend").wait_for()
        page.get_by_label("자동 수준 라벨", exact=True).uncheck()
        assert page.locator(".overlay-legend").count() == 0
        page.get_by_label("그리기 도구").select_option("horizontal_line")
        page.locator(".drawing-layer").first.click(position={"x": 350, "y": 120})
        drawing = page.evaluate("""() => {
            const p=JSON.parse(localStorage.getItem('cme.workstation.preferences.v2')||'{}');
            return p.chart?.drawings?.['NQ_YAHOO_MAX_HISTORY:1D'] || [];
        }""")
        assert len(drawing) == 1
        page.get_by_label("자동 분석 전체 ON/OFF", exact=True).uncheck()
        assert chart.get_attribute("data-support-count") == "0"
        assert page.evaluate("""() => {
            const p=JSON.parse(localStorage.getItem('cme.workstation.preferences.v2')||'{}');
            return p.chart?.drawings?.['NQ_YAHOO_MAX_HISTORY:1D'] || [];
        }""") == drawing
        page.reload()
        page.locator(".drawing-layer").first.wait_for()
        page.wait_for_function(
            "!document.querySelector('.interactive-chart > p').textContent.includes('가용 차트 자료 없음')",
            timeout=30000,
        )
        page.get_by_text("자동 분석 · 표시 설정", exact=True).click()
        assert not page.get_by_label("자동 분석 전체 ON/OFF", exact=True).is_checked()
        assert page.evaluate("""() => {
            const p=JSON.parse(localStorage.getItem('cme.workstation.preferences.v2')||'{}');
            return p.chart?.drawings?.['NQ_YAHOO_MAX_HISTORY:1D'] || [];
        }""") == drawing
        page.get_by_label("자동 분석 전체 ON/OFF", exact=True).check()
        page.get_by_role("tab", name="월별 전망", exact=True).click()
        page.locator(".forecast-table tbody tr").first.wait_for(timeout=60000)
        page.wait_for_function(
            "Number(document.querySelector('[data-support-count]').dataset.supportCount)>0"
        )
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(ARTIFACT_DIR / "part8_1-asset.png"), full_page=True)
        for asset in ["NQ", "GC", "SI", "CL", "NG"]:
            page.locator(".asset-selector button").filter(has_text=asset + " ·").click()
            page.get_by_role("tab", name="월별 전망", exact=True).click()
            page.locator(".forecast-table tbody tr").first.wait_for(timeout=60000)
            assert page.locator(".forecast-table tbody tr.predictive-row, .forecast-table tbody tr.benchmark-row").count() == 7
            page.get_by_role("tab", name="전략 / 거래 위험", exact=True).click()
            page.get_by_role("tabpanel").get_by_text(
                "복수 실행 제한", exact=True
            ).wait_for(timeout=30000)
        page.get_by_role("link", name="이벤트 캘린더", exact=True).click()
        page.get_by_label("월 선택").fill("2026-10")
        page.wait_for_function(
            "document.querySelectorAll('.calendar-day span').length>0", timeout=30000
        )
        page.get_by_role("button", name="다음 30일", exact=True).click()
        assert page.locator(".upcoming-rail .event-card").count() > 0
        assert page.locator(".weekdays").bounding_box()["height"] < 70
        page.screenshot(path=str(ARTIFACT_DIR / "part8_1-calendar.png"), full_page=True)
        page.get_by_text("일정 종류별 확인 범위 · 전체 합의 분류", exact=True).click()
        assert page.locator(".coverage-panel tbody tr").count() == len(TAXONOMY)
        for label in [
            "OPEC 공식 회의",
            "OPEC+ 공식 회의",
            "미국 선거",
            "의회 표결",
            "부채한도 기한",
            "제재 발효",
            "공식 휴전·합의 발효",
            "공식 확인 공급 차질",
        ]:
            page.get_by_role("cell", name=label, exact=True).wait_for()
        page.locator(".calendar-day").filter(has=page.locator("span")).first.click()
        page.get_by_test_id("event-detail").wait_for()
        page.get_by_role("button", name="닫기", exact=True).click()
        page.get_by_role("link", name="데이터 상태: 부분 연결", exact=False).click()
        page.get_by_role("heading", name="미래 일정 · 실적 · 정책 공식 소스").wait_for()
        page.get_by_role("rowheader", name="OPEC/OPEC+ 공식 일정", exact=True).wait_for(
            timeout=30000
        )
        page.screenshot(path=str(ARTIFACT_DIR / "part8_1-status.png"), full_page=True)
        page.set_viewport_size({"width": 800, "height": 1000})
        page.screenshot(
            path=str(ARTIFACT_DIR / "part8_1-status-800.png"), full_page=True
        )
        assert not errors, errors
        result = {
            "production_browser": "Chromium",
            "assets": 5,
            "forecasts_and_strategy_preserved": True,
            "all_overlay_toggles": True,
            "overlay_and_drawing_persistence": True,
            "future_calendar_month": "2026-10",
            "taxonomy_rows": len(TAXONOMY),
            "upcoming_30": True,
            "provider_status": True,
            "console_errors": errors,
        }
        Path(str(ARTIFACT_DIR / "part8_1-browser-result.json")).write_text(
            json.dumps(result, indent=2)
        )
        print(json.dumps(result))
        browser.close()


if __name__ == "__main__":
    main()
