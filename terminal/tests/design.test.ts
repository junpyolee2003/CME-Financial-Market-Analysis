import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("frozen design and production safety",()=>{
 const css=readFileSync(resolve(process.cwd(),"app/globals.css"),"utf8");
 it("uses frozen design tokens",()=>{for(const token of ["#14162b","#17192f","#1b1e36","#202442","#7478ff"])expect(css).toContain(token);expect(css).toContain('"Malgun Gothic"');});
 it("contains no production mock-price implementation",()=>{const files=["components/terminal-shell.tsx","components/asset-workspace.tsx","components/interactive-chart.tsx","lib/api.ts"];for(const f of files){const text=readFileSync(resolve(process.cwd(),f),"utf8");expect(text).not.toMatch(/MockMarketDataProvider|Math\.random\(|mock price/i);}});
 it("records a portable open-source chart implementation",()=>{const pkg=readFileSync(resolve(process.cwd(),"package.json"),"utf8");const chart=readFileSync(resolve(process.cwd(),"components/interactive-chart.tsx"),"utf8");expect(pkg).toContain("lightweight-charts");expect(chart).toContain("CandlestickSeries");expect(chart).toContain("LineSeries");});
 it("uses one centralized public API URL",()=>{const api=readFileSync(resolve(process.cwd(),"lib/api.ts"),"utf8");expect(api).toContain("NEXT_PUBLIC_API_BASE_URL");for(const f of ["components/terminal-shell.tsx","components/macro-workspace.tsx","components/asset-workspace.tsx","components/status-workspace.tsx"]){expect(readFileSync(resolve(process.cwd(),f),"utf8")).not.toContain("127.0.0.1:8000");}});
});
