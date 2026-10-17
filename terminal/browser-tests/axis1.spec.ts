import { test, expect } from '@playwright/test';

test('real API and production dashboard expose missing coverage, rejected model and pinned research',async({page,request})=>{
 const response=await request.get('http://127.0.0.1:8000/api/v1/axis1/nq');
 expect(response.ok()).toBeTruthy();
 const payload=await response.json();
 expect(payload.execution_permitted).toBe(false);expect(payload.forecast_return).toBeNull();
 expect(payload.validation.adopted).toBe(false);
 await page.goto('/assets');
 const panel=page.getByRole('region',{name:'1축 운영 분석과 원본 증거'});
 await expect(panel.getByText('핵심 자료 부족 · 시장 판단 보류',{exact:true})).toBeVisible();
 await expect(panel.getByText(/새 예측 모델 미채택/)).toBeVisible();
 await expect(panel.getByText(/뉴스 수신 범위 미확인/)).toBeVisible();
 await panel.locator('summary').filter({hasText:'팀원 원본 연구'}).click();
 await expect(panel.getByRole('link',{name:'원본',exact:true}).first()).toHaveAttribute('href',/154b214e5020884e/);
 await panel.getByRole('button',{name:'내용 보기',exact:true}).first().click();
 await expect(panel.getByText(/VERIFIED_PINNED_BLOB/)).toBeVisible();
 await page.screenshot({path:'test-results/axis1-nq.png',fullPage:true});
 await page.locator('.asset-selector').getByRole('button',{name:/^GC ·/}).click();
 await expect(panel.getByRole('heading',{name:'1축 · GC 운영 분석 / 원본 연구'})).toBeVisible();
 // The heading updates before the asynchronous catalog. Wait for the pinned
 // GC row before deciding whether the retained details element needs opening.
 await expect(panel.locator('a[href*="63db5c540d0a"]').first()).toHaveCount(1);
 if(!await panel.getByRole('link',{name:'원본',exact:true}).first().isVisible()) await panel.locator('summary').filter({hasText:'팀원 원본 연구'}).click();
 await expect(panel.getByRole('link',{name:'원본',exact:true}).first()).toHaveAttribute('href',/63db5c540d0a/);
 await page.screenshot({path:'test-results/axis1-gold.png',fullPage:true});
});

test('analysis API failure is visible',async({page})=>{
 await page.route('**/api/v1/axis1/**',route=>route.abort());
 await page.goto('/assets');
 const panel=page.getByRole('region',{name:'1축 운영 분석과 원본 증거'});
 await expect(panel.getByRole('alert')).toContainText('1축 분석 API 확인 실패');
 await expect(panel.getByText('운영 분석 확인 중 · 시장 판단 보류')).toBeVisible();
});
