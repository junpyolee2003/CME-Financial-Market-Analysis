import React from 'react';
import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {BPlusPanel,bplusStatusSchema} from '@/components/bplus-panel';
const payload={version:'2.0.0',mode:'RESEARCH_ONLY',status:'NOT_STARTED',execution_permitted:false,stage1:'BLOCKED',
 blockers:['STAGE1_BLOCKED','RULE_UNVERIFIED'],weekly:{rule_status:'RULE_UNVERIFIED',weekly_qualified_trade_count:null,
 observed_entry_orders:1,target_minimum:2,deadline_risk:'UNKNOWN_RULE'},approved_real_strategies:0,account_risk:null,decision:null,technical_daily:null};
it('separates unknown official counts, observed fills and research risk',()=>{
 const html=renderToStaticMarkup(<BPlusPanel initial={bplusStatusSchema.parse(payload)}/>);
 expect(html).toContain('주간 인정 거래: 미확인');expect(html).toContain('관측된 진입 체결 주문: 1회');
 expect(html).toContain('-6% SOFT_PAUSE');expect(html).toContain('승인된 실데이터 전략: 0개');
});
it('rejects a response claiming enabled execution or fabricated official count',()=>{
 expect(bplusStatusSchema.safeParse({...payload,execution_permitted:true}).success).toBe(false);
 expect(bplusStatusSchema.safeParse({...payload,approved_real_strategies:1}).success).toBe(false);
});
