import React from 'react';
import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ExploratoryPanel,exploratorySchema} from '@/components/exploratory-panel';
const fixture={version:'retrospective.status.v1',scope:'EXPLORATORY_RETROSPECTIVE',status:'INSUFFICIENT_EVIDENCE',stage1_engineering:'PASS',
 exploratory_use:'PERMITTED',pit_certified:false,actual_models_trained:24,approved_strategies:0,execution_permitted:false,telegram_live:false,
 source_rows:54000,partition_rows:{BROAD:5318,CLEAN21:4830},comparisons:[],blockers:['NO_NEWSITEM_ARCHIVE']};
it('distinguishes actual fit from PIT, approval and real Telegram connectivity',()=>{
 const html=renderToStaticMarkup(<ExploratoryPanel initial={exploratorySchema.parse(fixture)}/>);
 expect(html).toContain('실제 자료 학습 모델 24개');expect(html).toContain('PIT 인증 미완');expect(html).toContain('전략 승인 0개');expect(html).toContain('UNAVAILABLE');
});
it('rejects an exploratory status claiming PIT or trading approval',()=>{
 expect(exploratorySchema.safeParse({...fixture,pit_certified:true}).success).toBe(false);
 expect(exploratorySchema.safeParse({...fixture,approved_strategies:1}).success).toBe(false);
 expect(exploratorySchema.safeParse({...fixture,telegram_live:true}).success).toBe(false);
});
