import {test,expect} from '@playwright/test';
test('W2 shows coupon blocker separately from local engineering evidence',async({page,request})=>{
 const r=await request.get('http://127.0.0.1:8000/api/v1/trading/bplus/w2');expect(r.ok()).toBeTruthy();const s=await r.json();
 expect(s.cloud_status).toBe('CLOUD_HOSTING_PENDING_COUPON');expect(s.execution_permitted).toBe(false);expect(s.cloud_deployed).toBe(false);
 await page.goto('/trading');const panel=page.getByRole('region',{name:'W2 영속성·배포 준비'});
 await expect(panel).toContainText('CLOUD_HOSTING_PENDING_COUPON');await expect(panel).toContainText('실제 배포 미완료');
});
