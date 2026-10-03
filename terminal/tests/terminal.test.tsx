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
});
