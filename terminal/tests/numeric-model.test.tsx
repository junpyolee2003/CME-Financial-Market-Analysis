import React from 'react';
import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {NumericModelPanel,numericStatusSchema} from '@/components/numeric-model-panel';
const value={version:'numeric.shadow.v1',stage1:'BLOCKED',scope:'RESEARCH_ONLY',status:'SYNTHETIC_QA_ONLY',execution_permitted:false,
 validated_models:0,calibrated_real_probability:null,real_model_adoptions:0,blockers:['STAGE1_BLOCKED'],qa_rows:868};
it('labels synthetic metrics and absent real probabilities explicitly',()=>{
 const html=renderToStaticMarkup(<NumericModelPanel initial={numericStatusSchema.parse(value)}/>);
 expect(html).toContain('실데이터 승인 모델 0개');expect(html).toContain('합성 QA 868행');expect(html).toContain('시장 수익성이 아닙니다');
});
it('rejects a fabricated calibrated probability or approval',()=>{
 expect(numericStatusSchema.safeParse({...value,calibrated_real_probability:.9}).success).toBe(false);
 expect(numericStatusSchema.safeParse({...value,validated_models:1}).success).toBe(false);
 expect(numericStatusSchema.safeParse({...value,execution_permitted:true}).success).toBe(false);
});
