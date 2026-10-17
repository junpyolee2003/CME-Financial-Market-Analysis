import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {describe,it,expect} from 'vitest';
import {W2Panel,w2Schema} from '@/components/w2-panel';
const base={version:'w2.status.v1',status:'CONDITIONAL',cloud_status:'CLOUD_HOSTING_PENDING_COUPON',cloud_deployed:false,hosted_native_verified:false,execution_permitted:false,approved_models:0,architecture_decision:'PENDING_HOST_VALIDATION'};
describe('W2 hosting evidence',()=>{
 it('shows no confirmed deployment and exposes failed durability status',()=>{const html=renderToStaticMarkup(<W2Panel initial={{...base,version:'w2.status.v1',cloud_status:'CLOUD_HOSTING_PENDING_COUPON',cloud_deployed:false,hosted_native_verified:false,execution_permitted:false,approved_models:0,status:'BLOCKED_RECURRENT_SQLITE_CORRUPTION'}}/>);expect(html).toContain('실제 배포 미완료');expect(html).toContain('무료 쿠폰 미지급');expect(html).toContain('BLOCKED_RECURRENT_SQLITE_CORRUPTION');});
 it('rejects hosting claims and model activation',()=>{expect(w2Schema.safeParse(base).success).toBe(true);for(const patch of [{cloud_deployed:true},{hosted_native_verified:true},{execution_permitted:true},{approved_models:1}])expect(w2Schema.safeParse({...base,...patch}).success).toBe(false);});
});
