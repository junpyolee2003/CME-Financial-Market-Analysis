import React from 'react';
import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {CoreMLPanel,coreSchema} from '@/components/core-ml-panel';
const fixture={version:'core_ml.status.v1',scope:'EXPLORATORY_RETROSPECTIVE',status:'INSUFFICIENT_EVIDENCE',execution_permitted:false,approved_models:0,
 pit_certified:false,new_final_holdout:'NEW_FINAL_HOLDOUT_UNAVAILABLE',old_966_reused:false,models_trained:24,comparisons:[],blockers:['NO_NEW_UNSEEN_FINAL']};
it('separates development ML fits from spent holdout and approval',()=>{
 const html=renderToStaticMarkup(<CoreMLPanel initial={coreSchema.parse(fixture)}/>);
 expect(html).toContain('실제 학습 모델 24개');expect(html).toContain('홀드아웃 재사용 금지');expect(html).toContain('실제 전략 승인 0개');
});
it('rejects model promotion or exposed final reuse',()=>{
 for(const change of [{approved_models:1},{execution_permitted:true},{old_966_reused:true},{pit_certified:true}])expect(coreSchema.safeParse({...fixture,...change}).success).toBe(false);
});
