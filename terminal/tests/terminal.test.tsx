import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PRIMARY_WORKSPACES, ASSET_FALLBACKS, TOP_ASSETS } from "@/config/navigation";
import { API_BASE_URL } from "@/lib/api";
import { MacroWorkspace } from "@/components/macro-workspace";
import { AssetWorkspace } from "@/components/asset-workspace";
import { CalendarWorkspace } from "@/components/calendar-workspace";
import { StatusWorkspace } from "@/components/status-workspace";

describe("terminal contracts",()=>{
 it("has exactly three Korean primary workspaces",()=>expect(PRIMARY_WORKSPACES.map(x=>x.label)).toEqual(["매크로 레짐","상품 분석","이벤트 캘린더"]));
 it("centralizes the Python API base URL",()=>expect(API_BASE_URL).toMatch(/^https?:\/\//));
 it("contains five standard and micro assets",()=>{expect(TOP_ASSETS).toHaveLength(5);expect(ASSET_FALLBACKS.map(x=>[x[0],x[2]])).toEqual([["NQ","MNQ"],["GC","MGC"],["SI","SIL"],["CL","MCL"],["NG","MNG"]]);});
 it("renders macro hero and six macro blocks",()=>{const html=renderToStaticMarkup(<MacroWorkspace/>);expect(html).toContain("현재 매크로 레짐");for(const label of ["성장","물가","고용","금리","금융여건","시장위험"])expect(html).toContain(label);});
 it("renders provider and entitlement degradation in Korean",()=>{const html=renderToStaticMarkup(<StatusWorkspace/>);expect(html).toContain("권한 필요");expect(html).toContain("공급자 미연결");});
 it("renders asset and options shells without a production quote",()=>{const html=renderToStaticMarkup(<AssetWorkspace/>);for(const label of ["NASDAQ-100","금","은","WTI","천연가스"])expect(html).toContain(label);expect(html).toContain("현재 옵션 체인:");expect(html).toContain("권한 필요");expect(html).toContain("현재 실제 계약 시세 공급자 미연결");expect(html).not.toMatch(/MockMarketDataProvider|MOCK MARKET DATA/);});
 it("renders the calendar shell and null-consensus policy",()=>{const html=renderToStaticMarkup(<CalendarWorkspace/>);expect(html).toContain("월간");expect(html).toContain("주간");expect(html).toContain("리스트");expect(html).toContain("승인된 공급자");});
 it("does not render model outputs reserved for later parts",()=>{const html=renderToStaticMarkup(<AssetWorkspace/>);expect(html).not.toMatch(/Bull\s*\d+%|Bear\s*\d+%|expected return|expected price|LONG|SHORT/);});
 it("renders integrated asset sections and current-versus-history labels",()=>{const html=renderToStaticMarkup(<AssetWorkspace/>);for(const label of ["현재 상태","펀더멘털","기술적 분석","선물곡선","포지셔닝","교차자산","역사적 근거"])expect(html).toContain(label);expect(html).toContain("실제 라이브 아님");expect(html).toContain("SCHEMA_READY_VALIDATION_PENDING");});
 it("renders interactive chart modes without candle mode for scalar claims",()=>{const html=renderToStaticMarkup(<AssetWorkspace/>);expect(html).toContain('data-testid="interactive-chart"');expect(html).toContain("캔들");expect(html).toContain("라인");expect(html).toContain("줌 · 팬 · 크로스헤어");});
 it("renders options governance classifications",()=>{const html=renderToStaticMarkup(<AssetWorkspace/>);for(const label of ["OBSERVED","DERIVED","ASSUMPTION_DEPENDENT","ETF 옵션 대체 금지"])expect(html).toContain(label);});
 it("renders calendar views filters null consensus and KST policy",()=>{const html=renderToStaticMarkup(<CalendarWorkspace/>);for(const label of ["월간","주간","리스트","거시경제","Fed/금리","에너지","CFTC","컨센서스 공급자 없음","KST"])expect(html).toContain(label);});
});
