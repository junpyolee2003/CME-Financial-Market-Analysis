import {test,expect} from '@playwright/test';
test('B+ production API and dashboard remain blocked and distinguish weekly rules',async({page,request})=>{
 const response=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus');expect(response.ok()).toBeTruthy();
 const value=await response.json();expect(value.stage1).toBe('BLOCKED');expect(value.execution_permitted).toBe(false);
 expect(value.weekly.weekly_qualified_trade_count).toBeNull();expect(value.approved_real_strategies).toBe(0);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'B+ 전략·위험·주간 규정 관제'});
 await expect(panel.getByText(/주간 인정 거래: 미확인/)).toBeVisible();
 await expect(panel.getByText(/초기 자산 -6% SOFT_PAUSE/)).toBeVisible();
 await expect(panel.getByText(/승인된 실데이터 전략: 0개/)).toBeVisible();
});
