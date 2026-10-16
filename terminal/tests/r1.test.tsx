import React from 'react';
import {it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {R1Panel,r1Schema} from '@/components/r1-panel';
const fixture={version:'r1.status.v1',scope:'EXPLORATORY_RETROSPECTIVE',status:'INSUFFICIENT_EVIDENCE',execution_permitted:false,approved_models:0,actual_forward_rows:0,forward_predictions:0,matured_outcomes:0,actual_nq_rows:0,news_rows:0,new_models:12,old_966_used:false,independent_final_rows:0,comparisons:[],blockers:[]};
it('shows actual zero forward observations separately from fitted research models',()=>{
 const html=renderToStaticMarkup(<R1Panel initial={r1Schema.parse(fixture)}/>);expect(html).toContain('실제 Forward 수신 0행');expect(html).toContain('추가 학습 모델 12개');expect(html).toContain('승인 0개');
});
it('does not accept trading approval or exposed final reuse',()=>{
 for(const change of [{approved_models:1},{execution_permitted:true},{old_966_used:true}])expect(r1Schema.safeParse({...fixture,...change}).success).toBe(false);
});
