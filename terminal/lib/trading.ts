import { z } from 'zod';
export const tradingStatusSchema = z.object({
  mode:z.string(),status:z.string(),broker_mutations_enabled:z.literal(false),blockers:z.array(z.string()),
  orders:z.array(z.record(z.string(),z.unknown())),working_orders:z.array(z.record(z.string(),z.unknown())),
  position:z.record(z.string(),z.unknown()).nullable(),events:z.array(z.record(z.string(),z.unknown())),
  equity_curve:z.array(z.object({at_utc:z.string(),equity_usd:z.number().finite(),
    bar:z.object({open:z.number(),high:z.number(),low:z.number(),close:z.number(),volume:z.number()}).optional()}).passthrough()),
  equity_usd:z.number().finite().optional(),unrealized_pnl_usd:z.number().finite().optional(),
  return_fraction:z.number().finite().optional(),mdd_fraction:z.number().finite().optional(),
  decision:z.record(z.string(),z.any()).nullable().optional(),last_bar_at_utc:z.string().nullable().optional(),
  halt_reason:z.string().nullable().optional(),research_status:z.string(),macro_context:z.record(z.string(),z.any()),
}).passthrough();
export type TradingStatus = z.infer<typeof tradingStatusSchema>;
export const blockedTradingStatus:TradingStatus={mode:'DEVELOPMENT_ONLY',status:'NOT_STARTED',
  broker_mutations_enabled:false,blockers:['CME_REALTIME_UNVERIFIED','NO_APPROVED_RELEASE','USER_APPROVAL_REQUIRED'],
  orders:[],working_orders:[],position:null,events:[],equity_curve:[],research_status:'NOT_VALIDATED',
  macro_context:{status:'RESEARCH_ONLY',event_gate_status:'UNKNOWN'}};
export function equityPath(rows:{equity_usd:number}[]):string {
  if(rows.length<2)return '';
  const values=rows.map(x=>x.equity_usd),min=Math.min(...values),range=Math.max(...values)-min||1;
  return values.map((y,i)=>`${i===0?'M':'L'}${(i/(rows.length-1)*900).toFixed(2)},${(160-(y-min)/range*140).toFixed(2)}`).join(' ');
}
