import { z } from "zod";

export const freshnessSchema = z.enum([
  "REALTIME_ENTITLED", "DELAYED", "STALE", "AUXILIARY", "EOD", "CURRENT_SCHEDULED",
  "UNAVAILABLE", "PROVIDER_ERROR", "ENTITLEMENT_REQUIRED", "LICENSE_REQUIRED",
]);

export const assetSchema = z.object({
  asset_id: z.enum(["NQ", "GC", "SI", "CL", "NG"]),
  display_name_ko: z.string(), display_name_en: z.string(), exchange: z.string(),
  standard_symbol: z.string(), micro_symbol: z.string(), asset_class: z.string(), price_unit: z.string(),
  preferred_current_contract_role: z.literal("ACTUAL_CURRENT_CONTRACT"), options_identity: z.string(),
  chart_group: z.string(), driver_profile_id: z.string(), production_status: z.string(),
  current_contract_status: z.string(), auxiliary_research_symbol: z.string(),
});

export const regimeSchema = z.object({
  final_regime: z.string(), statistical_regime: z.string(), economic_regime: z.string(), risk_overlay: z.string(),
  confidence: z.number().nullable(), evidence_state: z.string(), effective_date: z.string(), recorded_at: z.string(),
  freshness_status: freshnessSchema, freshness_label_ko: z.string(), source_mode: z.string(), refit_performed: z.literal(false),
});

export const overviewSchema = z.object({
  regime: regimeSchema,
  operational_regime: regimeSchema.optional(),
  explanation: z.object({headline_ko:z.string(),summary_ko:z.string(),limitations:z.array(z.string())}).passthrough(),
  blocks: z.array(z.object({id:z.string(),label_ko:z.string(),state:z.string()})),
  fast_market_context: z.array(z.object({
    asset:z.string(),
    status:z.string(),
    directional_state:z.string().nullable().optional(),
    directional_score:z.number().nullable().optional(),
    volatility_state:z.string().nullable().optional(),
    volume_state:z.string().nullable().optional(),
    source_timestamp:z.string().nullable().optional(),
    source_role:z.string(),
    actual_contract:z.literal(false),
    cme_realtime_claim:z.literal(false),
  })).optional(),
  transmission: z.array(z.object({driver:z.string(),current_state:z.string(),affected_asset:z.string(),historical_evidence_status:z.string(),mechanism_description_ko:z.string(),confidence_status:z.string(),causal_claim_allowed:z.literal(false)})),
});

export const providerSchema = z.object({
  provider_id:z.string(),provider_name:z.string(),category:z.string(),configured:z.boolean(),connection_status:z.string(),
  freshness_status:freshnessSchema,degraded_mode:z.boolean(),affected_components:z.array(z.string()),
}).passthrough();

export type Asset = z.infer<typeof assetSchema>;
export type MacroOverview = z.infer<typeof overviewSchema>;
export type Provider = z.infer<typeof providerSchema>;

export type CalendarEvent = {
  event_id:string; event_type:string; title_ko:string; scheduled_time:string|null; timezone:string|null; status:string;
  prior:number|string|null; consensus:number|string|null; actual:number|string|null; revised:number|string|null;
  surprise:number|string|null; affected_assets:string[]; importance:string; source:string; source_role:string;
  verification_status:string; transmission:string|null; scenario_link_status:string; chart_marker_status:string;
};
