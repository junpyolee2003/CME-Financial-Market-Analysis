import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {describe,it,expect} from 'vitest';
import {TradingWorkspace} from '@/components/trading-workspace';
import {blockedTradingStatus,equityPath,tradingStatusSchema} from '@/lib/trading';
describe('MNQ development monitor',()=>{
 it('renders a blocked monitor without invented performance or activation',()=>{
  const html=renderToStaticMarkup(<TradingWorkspace/>);expect(html).toContain('증권사 주문 비활성화');
  expect(html).toContain('가상 실행 중지');expect(html).toContain('실제 계약 시세 연결 전');expect(html).not.toContain('매매 활성화');
 });
 it('rejects a server response that claims broker activation',()=>{
  expect(tradingStatusSchema.safeParse({...blockedTradingStatus,broker_mutations_enabled:true}).success).toBe(false);
  expect(tradingStatusSchema.safeParse({...blockedTradingStatus,equity_usd:NaN}).success).toBe(false);
 });
 it('derives the equity path from supplied marks',()=>{
  expect(equityPath([])).toBe('');expect(equityPath([{equity_usd:100},{equity_usd:90}])).toBe('M0.00,20.00 L900.00,160.00');
 });
});
