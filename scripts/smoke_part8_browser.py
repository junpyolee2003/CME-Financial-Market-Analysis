from playwright.sync_api import sync_playwright
import json
import argparse
import shutil
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--web',default='http://127.0.0.1:3000')
parser.add_argument('--api',default='http://127.0.0.1:8000')
args=parser.parse_args()
output=Path(__file__).resolve().parents[1]/'data/runtime/terminal/browser-smoke'
output.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=shutil.which('chromium'),headless=True,args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':1440,'height':1000})
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.route('http://127.0.0.1:8000/**',lambda route:route.continue_(url=route.request.url.replace('http://127.0.0.1:8000',args.api)))
 page.goto(args.web+'/')
 page.get_by_role('heading',name='고물가 · 성장 둔화').wait_for(timeout=60000)
 page.get_by_role('button',name='DGS2',exact=True).wait_for(timeout=60000)
 page.get_by_role('button',name='DGS2',exact=True).click()
 page.locator('canvas').first.wait_for()
 assert page.locator('canvas').first.bounding_box()['width']>600
 page.evaluate('window.scrollTo(0,0)'); page.screenshot(path=str(output/'macro.png'),full_page=True)
 page.get_by_role('link',name='상품 분석',exact=True).click()
 for asset in ['NQ','GC','SI','CL','NG']:
  page.locator('.asset-selector button').filter(has_text=asset+' ·').click()
  page.get_by_role('tab',name='월별 전망',exact=True).click()
  page.get_by_role('tabpanel').get_by_text('경험적 표본외 잔차 분포',exact=False).wait_for(timeout=60000)
  assert page.get_by_role('tabpanel').locator('tbody tr').count()==7
  page.get_by_role('tab',name='전략 / 거래 위험',exact=True).click()
  page.get_by_role('tabpanel').get_by_text('복수 실행 제한',exact=True).wait_for(timeout=30000)
  page.get_by_role('tab',name='선물 옵션',exact=True).click()
  page.get_by_role('heading',name='현재 옵션 체인: 권한 필요 / 라이선스 필요').wait_for()
 page.get_by_role('tab',name='월별 전망',exact=True).click()
 page.evaluate('window.scrollTo(0,0)'); page.screenshot(path=str(output/'asset.png'),full_page=True)
 page.get_by_role('button',name='1W',exact=True).click()
 page.get_by_label('지표',exact=True).select_option('RSI')
 page.get_by_label('그리기 도구').select_option('horizontal_line')
 page.locator('.drawing-layer').click(position={'x':350,'y':120})
 assert page.evaluate("JSON.parse(localStorage.getItem('cme.drawings.v1.NG')).length")==1
 page.get_by_role('link',name='이벤트 캘린더',exact=True).click()
 page.get_by_label('월 선택').fill('2026-09')
 page.wait_for_function("document.querySelectorAll('.calendar-day span').length>0",timeout=30000)
 page.locator('.calendar-day').filter(has=page.locator('span')).first.click()
 page.get_by_test_id('event-detail').wait_for()
 page.evaluate('window.scrollTo(0,0)'); page.screenshot(path=str(output/'calendar.png'),full_page=True)
 assert len(errors)==0,errors
 (output/'result.json').write_text(json.dumps({'status':'PASS','assets':5,'browser_errors':errors,'scope':'production browser; optional test URL routing'}))
 print(json.dumps({'assets':5,'forecast_tables':5,'strategy_panels':5,'option_gaps':5,'calendar_date_drawer':True,'chart_drawings_persist':True,'console_errors':errors}))
 browser.close()
