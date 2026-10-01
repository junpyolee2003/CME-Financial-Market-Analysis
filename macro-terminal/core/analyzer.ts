import { SCORING as W } from "@/config/scoring";
import type {
  Analysis,
  Asset,
  Category,
  Impact,
  NewsAnalyzer,
  NormalizedNews,
  ScoreComponent,
} from "./types";

type Rule = {
  id: string;
  pattern: RegExp;
  weight: number;
  assets: Asset[];
  categories: Category[];
  why: string;
  transmission: string;
};
const MACRO: Asset[] = ["NASDAQ", "SP500", "GOLD", "SILVER", "DXY", "UST2Y", "UST10Y"];
const BOND_ENTITY =
  /\b(?:treasur(?:y|ies)|usts?|gilts?|oats?|bunds?|btps?|jgbs?|sovereign bonds?|government bonds?)\b/i;
const BOND_SIGNAL =
  /\b(?:yield(?:s)?|(?:2|5|10|20|30)\s*[- ]?\s*(?:y|yr|yrs|year|years)(?:-old)?|basis points?|bps|curve|steepen(?:ing|s|ed)?|flatten(?:ing|s|ed)?|inversion|invert(?:ed|s)?|auction|issuance|bid-to-cover)\b/i;
const TENOR_YIELD =
  /\b(?:2|5|10|20|30)\s*[- ]?\s*(?:y|yr|yrs|year|years)(?:-old)?\b.{0,35}\byield(?:s)?\b|\byield(?:s)?\b.{0,35}\b(?:2|5|10|20|30)\s*[- ]?\s*(?:y|yr|yrs|year|years)(?:-old)?\b/i;
const BOND_SURPRISE =
  /\b(?:highest since|lowest since|record high|record low|biggest move|biggest rise|biggest fall|jumps?|surges?|plunges?|spikes?)\b/i;
const EXPLICIT_BREAKING = /(?:^|[\s:!\-])(?:breaking|just in|flash|urgent)(?=\s|:|!|\-)/i;

function isBondMarketNews(text: string) {
  return (BOND_ENTITY.test(text) && BOND_SIGNAL.test(text)) || TENOR_YIELD.test(text);
}

function bondMarket(text: string) {
  if (/\b(?:u\.?s\.?|united states|treasur(?:y|ies)|usts?)\b/i.test(text))
    return { eventType: "US_TREASURY_RATES", country: "US" };
  if (/\b(?:u\.?k\.?|united kingdom|british|gilts?)\b/i.test(text))
    return { eventType: "UK_GILT_RATES", country: "GB" };
  if (/\b(?:german(?:y)?|bunds?)\b/i.test(text)) return { eventType: "GERMAN_BUND_RATES", country: "DE" };
  if (/\b(?:french|france|oats?)\b/i.test(text)) return { eventType: "FRENCH_OAT_RATES", country: "FR" };
  if (/\b(?:italian|italy|btps?)\b/i.test(text)) return { eventType: "ITALIAN_BTP_RATES", country: "IT" };
  if (/\b(?:japan(?:ese)?|jgbs?)\b/i.test(text)) return { eventType: "JAPANESE_JGB_RATES", country: "JP" };
  return { eventType: "SOVEREIGN_BOND_RATES", country: null };
}
export const RULES: Rule[] = [
  {
    id: "FED_DECISION",
    pattern:
      /\bfomc\b|fed.{0,35}(rate decision|raises rates|cuts rates)|emergency.{0,25}(central bank|rate|intervention)/i,
    weight: W.FED_DECISION,
    assets: MACRO,
    categories: ["FED", "RATES", "LIQUIDITY"],
    why: "정책금리와 유동성 경로가 여러 자산의 할인율을 바꿀 수 있습니다.",
    transmission: "정책금리 기대 → 국채 금리·달러 → 주식 할인율·귀금속 기회비용",
  },
  {
    id: "INFLATION_RELEASE",
    pattern: /\b(core )?(cpi|pce)\b|consumer price index|personal consumption expenditures/i,
    weight: W.MACRO_RELEASE,
    assets: MACRO,
    categories: ["INFLATION", "FED", "RATES", "USD"],
    why: "물가 서프라이즈는 Fed 경로와 실질금리 기대를 바꿀 수 있습니다.",
    transmission: "물가 vs 예상 → 정책금리 재평가 → 국채 금리·달러 → 성장주·금·은",
  },
  {
    id: "EMPLOYMENT_RELEASE",
    pattern: /non.?farm|\bnfp\b|unemployment rate/i,
    weight: W.MACRO_RELEASE,
    assets: MACRO,
    categories: ["EMPLOYMENT", "FED", "RATES"],
    why: "고용과 실업률은 정책금리 및 경기 기대의 핵심 변수입니다.",
    transmission: "노동시장 → 임금·수요 → Fed 경로 → 금리·위험자산",
  },
  {
    id: "GROWTH_RELEASE",
    pattern: /\bgdp\b|\bism\b|retail sales/i,
    weight: W.MACRO_RELEASE,
    assets: [...MACRO, "COPPER", "WTI"],
    categories: ["GROWTH", "RATES"],
    why: "성장 지표는 수요 전망과 정책금리 기대에 동시에 영향을 줍니다.",
    transmission: "성장 서프라이즈 → 수요·금리 기대 → 주식·산업 원자재",
  },
  {
    id: "FED_SPEECH",
    pattern: /powell|fed (governor|chair|official)|federal reserve|\bfed\b/i,
    weight: W.FED_SPEECH,
    assets: MACRO,
    categories: ["FED", "RATES"],
    why: "Fed 발언은 향후 금리 경로에 대한 시장 기대를 바꿀 수 있습니다.",
    transmission: "정책 커뮤니케이션 → 금리 선물 → 국채·달러·주식·금",
  },
  {
    id: "RATES_BONDS",
    pattern:
      /(?=.*\b(?:treasur(?:y|ies)|usts?|gilts?|oats?|bunds?|btps?|jgbs?|sovereign bonds?|government bonds?)\b)(?=.*\b(?:yield(?:s)?|(?:2|5|10|20|30)\s*[- ]?\s*(?:y|yr|yrs|year|years)|basis points?|bps|curve|steepen(?:ing|s|ed)?|flatten(?:ing|s|ed)?|inversion|auction|issuance|bid-to-cover)\b)|(?=.*\b(?:2|5|10|20|30)\s*[- ]?\s*(?:y|yr|yrs|year|years)\b)(?=.*\byield(?:s)?\b)/i,
    weight: W.RATES_BONDS,
    assets: MACRO,
    categories: ["RATES", "BONDS"],
    why: "Sovereign yields and curve changes reprice discount rates across equities, currencies and metals.",
    transmission: "Sovereign yield / auction -> global discount rates -> USD, equities and precious metals",
  },
  {
    id: "SECONDARY_MACRO",
    pattern:
      /jobless claims|\bjolts\b|consumer confidence|\bpmi\b|inflation expectation|\becb\b|\bboj\b|pboc.{0,30}(rate|policy)|treasury (auction|issuance)|(?:treasury |real |2y |10y )yield|dollar index|\bdxy\b|liquidity/i,
    weight: W.SECONDARY_MACRO,
    assets: MACRO,
    categories: ["RATES", "BONDS", "USD"],
    why: "금리·달러·유동성 변화는 자산 간 가격 연결에 영향을 줍니다.",
    transmission: "정책·자금 수급 → 금리·달러 → 자산 가치 평가",
  },
  {
    id: "GEOPOLITICAL_ATTACK",
    pattern:
      /(?=.*\b(iran\w*|israel\w*|russia\w*|ukrain\w*|hormuz|middle east|saudi|iraq|energy|oil|lng)\b)(?=.*\b(attack\w*|strike\w*|war|missile\w*|drone\w*|explosion|ceasefire)\b)/i,
    weight: W.GEOPOLITICAL_ATTACK,
    assets: ["WTI", "BRENT", "GOLD", "NASDAQ", "COMMODITIES"],
    categories: ["GEOPOLITICS", "ENERGY", "OIL"],
    why: "공급 차질과 위험회피가 에너지 위험 프리미엄과 안전자산 수요를 높일 수 있습니다.",
    transmission: "물리적 공급·운송 위험 → 에너지 가격·인플레이션 → 위험선호·금",
  },
  {
    id: "GEOPOLITICAL_CONTEXT",
    pattern: /us.?china tensions|us.?russia tensions|hormuz|middle east|geopolitical risk/i,
    weight: W.GEOPOLITICAL_CONTEXT,
    assets: ["GOLD", "WTI", "NASDAQ"],
    categories: ["GEOPOLITICS"],
    why: "지정학적 긴장은 실제 정책·공급 변화로 이어지는지 확인해야 합니다.",
    transmission: "외교 긴장 → 위험 프리미엄 → 안전자산·에너지",
  },
  {
    id: "OPEC_SUPPLY",
    pattern: /\bopec\+?|production (cut|increase)|output (cut|increase)|cuts production|raises production/i,
    weight: W.OPEC_SUPPLY,
    assets: ["WTI", "BRENT", "COMMODITIES", "NASDAQ"],
    categories: ["OPEC", "OIL", "ENERGY", "INFLATION"],
    why: "원유 공급 조정은 수급 균형과 인플레이션 기대에 영향을 줍니다.",
    transmission: "원유 공급 → 원유 가격 → 기대 인플레이션·소비 비용",
  },
  {
    id: "GAS_DISRUPTION",
    pattern:
      /(?=.*(freeport|sabine pass|corpus christi|lng|natural gas|pipeline))(?=.*(outage|shutdown|explosion|freeze|disruption|halt))/i,
    weight: W.GAS_DISRUPTION,
    assets: ["NATGAS"],
    categories: ["NATGAS", "ENERGY"],
    why: "미국 LNG 수출시설 중단은 미국 내 가스 수요를 줄일 수 있고, 생산·파이프라인 장애는 공급을 줄일 수 있습니다.",
    transmission: "장애 위치 → 미국 공급 또는 LNG feedgas 수요 → Henry Hub 수급",
  },
  {
    id: "GAS_DRIVER",
    pattern:
      /natural gas|\bnatgas\b|\blng\b|freeport|sabine pass|corpus christi|\bnoaa\b|\becmwf\b|\bgfs\b|weather model|\bhdd\b|\bcdd\b|feedgas|production freeze|henry hub|\bbcf\b|gas storage|gas (withdrawal|injection)|pipeline outage/i,
    weight: W.GAS_DRIVER,
    assets: ["NATGAS"],
    categories: ["NATGAS", "ENERGY"],
    why: "기온·재고·생산·LNG 수요가 미국 천연가스의 단기 수급을 결정합니다.",
    transmission: "날씨·재고·생산·수출 → 미국 가스 수급 → Henry Hub",
  },
  {
    id: "OIL_DRIVER",
    pattern:
      /eia crude|api inventories|strategic petroleum reserve|\bspr\b|oil tanker|refinery outage|pipeline disruption|us shale|saudi arabia|russia.{0,25}(oil|energy)|iraq.{0,25}(oil|output)|crude invent/i,
    weight: W.OIL_DRIVER,
    assets: ["WTI", "BRENT", "COMMODITIES"],
    categories: ["OIL", "ENERGY"],
    why: "재고·생산·정제·운송 변화는 원유의 가용 공급을 바꿉니다.",
    transmission: "재고·물리적 공급 → 현물 수급 → 원유 선물",
  },
  {
    id: "METALS_DRIVER",
    pattern:
      /gold|silver|central bank.{0,20}buying|pboc.{0,20}reserves|etf (inflows|outflows)|comex|\bcftc\b|solar demand|industrial demand/i,
    weight: W.METALS_DRIVER,
    assets: ["GOLD", "SILVER"],
    categories: ["METALS", "GOLD", "SILVER"],
    why: "실물·투자 수요와 포지셔닝 변화는 귀금속 가격에 영향을 줍니다.",
    transmission: "중앙은행·ETF·산업 수요 → 금·은 수급 → 가격",
  },
  {
    id: "CHINA_POLICY",
    pattern: /china.{0,40}(stimulus|demand|policy)|pboc.{0,30}(stimulus|cut)/i,
    weight: W.CHINA_POLICY,
    assets: ["COPPER", "SILVER", "WTI", "NASDAQ", "COMMODITIES"],
    categories: ["CHINA", "GROWTH", "LIQUIDITY"],
    why: "중국 수요와 부양책은 산업 원자재와 글로벌 성장 기대에 영향을 줍니다.",
    transmission: "중국 정책 → 투자·소비 수요 → 금속·에너지·기업 매출",
  },
  {
    id: "TRADE_POLICY",
    pattern: /sanction\w*|tariff\w*|export (control|restriction|ban)\w*|government.{0,25}(policy|emergency)/i,
    weight: W.TRADE_POLICY,
    assets: ["NASDAQ", "SP500", "COPPER", "COMMODITIES"],
    categories: ["TRADE", "GEOPOLITICS"],
    why: "제재·관세·수출 통제는 기업 매출, 비용과 공급 경로를 바꿀 수 있습니다.",
    transmission: "정책 제약 → 공급망·가격·마진 → 주식·원자재",
  },
  {
    id: "EQUITY_DRIVER",
    pattern: /semiconductor|\bai\b|nasdaq|earnings/i,
    weight: W.EQUITY_DRIVER,
    assets: ["NASDAQ", "SP500"],
    categories: ["EQUITIES"],
    why: "기술주 수익 전망과 공급망 변화는 Nasdaq의 이익 기대에 영향을 줍니다.",
    transmission: "기술 수요·공급 → 매출·마진 → 기술주",
  },
];

function impact(asset: Asset, direction: Impact["direction"]): Impact {
  return {
    asset,
    direction,
    confidence: direction === "uncertain" ? "low" : "medium",
    basis: asset.startsWith("UST") ? "yield" : "price",
  };
}
function directions(text: string, assets: Asset[], eventType: string): Impact[] {
  // Negated, speculative or internally mixed claims are deliberately not assigned a direction.
  if (/\b(no|not|denies|denied|rumou?r|unconfirmed|could|may|might)\b/i.test(text))
    return assets.slice(0, 5).map((a) => impact(a, "uncertain"));
  if (eventType === "INFLATION_RELEASE") {
    const values = text.match(
      /(\d+(?:\.\d+)?)\s*%?\s*(?:vs\.?|versus|,?\s*est\.?|,?\s*expected)\s*(\d+(?:\.\d+)?)/i,
    );
    const hot =
      /higher than expected|above expectations|hotter than expected/i.test(text) ||
      (values && +values[1] > +values[2]);
    const cool =
      /lower than expected|below expectations|cooler than expected/i.test(text) ||
      (values && +values[1] < +values[2]);
    if (hot || cool)
      return [
        impact("NASDAQ", hot ? "bearish" : "bullish"),
        impact("DXY", hot ? "bullish" : "bearish"),
        impact("UST2Y", hot ? "bullish" : "bearish"),
        impact("UST10Y", hot ? "bullish" : "bearish"),
        impact("GOLD", hot ? "bearish" : "bullish"),
      ];
  }
  if (/FED/.test(eventType) && /dovish|cut rates|cuts rates|easing/i.test(text))
    return [
      impact("NASDAQ", "bullish"),
      impact("GOLD", "bullish"),
      impact("DXY", "bearish"),
      impact("UST10Y", "bearish"),
    ];
  if (/FED/.test(eventType) && /hawkish|higher for longer|raises rates/i.test(text))
    return [
      impact("NASDAQ", "bearish"),
      impact("GOLD", "bearish"),
      impact("DXY", "bullish"),
      impact("UST2Y", "bullish"),
    ];
  if (eventType === "OPEC_SUPPLY" && /cut/i.test(text))
    return [impact("WTI", "bullish"), impact("BRENT", "bullish"), impact("NASDAQ", "bearish")];
  if (eventType === "OPEC_SUPPLY" && /increase|raises production/i.test(text))
    return [impact("WTI", "bearish"), impact("BRENT", "bearish")];
  if (
    eventType === "GAS_DISRUPTION" &&
    /freeport|sabine pass|corpus christi|lng (export|feedgas)/i.test(text)
  )
    return [impact("NATGAS", "bearish")];
  if (eventType === "GAS_DISRUPTION" && /production freeze/i.test(text)) return [impact("NATGAS", "bullish")];
  if (eventType === "GEOPOLITICAL_ATTACK" && !/ceasefire/i.test(text))
    return [impact("WTI", "bullish"), impact("GOLD", "bullish"), impact("NASDAQ", "bearish")];
  return assets.slice(0, 5).map((a) => impact(a, "uncertain"));
}

export class RuleBasedAnalyzer implements NewsAnalyzer {
  analyze(item: NormalizedNews): Analysis {
    const text = item.body;
    const matches = RULES.filter((r) => r.pattern.test(text)).sort((a, b) => b.weight - a.weight);
    const top = matches[0];
    const assets = [...new Set(matches.flatMap((r) => r.assets))];
    const categories = [...new Set(matches.flatMap((r) => r.categories))];
    if (/sanction/i.test(text)) categories.push("SANCTIONS");
    if (/tariff/i.test(text)) categories.push("TARIFFS");
    if (/china|pboc/i.test(text)) categories.push("CHINA");
    const bondNews = isBondMarketNews(text);
    const bond = bondNews ? bondMarket(text) : null;
    const explicitBreaking = EXPLICIT_BREAKING.test(item.headline);
    const unexpected =
      !!top &&
      /unexpected|surprise|emergency|halt|attack|strike|missile|sanction|tariff|intervention|unscheduled|production cut|output cut|shutdown|outage|explosion/i.test(
        text,
      );
    const numericSurprise = !!top && /\d.*(?:vs|est\.|expected)/i.test(text);
    const bondSurprise = bondNews && BOND_SURPRISE.test(text);
    const breakdown: ScoreComponent[] = [
      { label: "Base", points: W.BASE, evidence: "All normalized headlines" },
    ];
    if (top)
      breakdown.push({ label: top.id, points: top.weight, evidence: text.match(top.pattern)?.[0] || top.id });
    if (assets.length)
      breakdown.push({ label: "Asset relevance", points: W.ASSET_RELEVANCE, evidence: assets.join(", ") });
    if (unexpected || numericSurprise || bondSurprise)
      breakdown.push({
        label: "Surprise / reported comparison",
        points: W.SURPRISE,
        evidence: bondSurprise
          ? "Exceptional sovereign-bond move language"
          : unexpected
            ? "Unexpected-event language"
            : "Actual / expected comparison",
      });
    const raw = breakdown.reduce((n, x) => n + x.points, 0);
    if (raw > W.MAX_SCORE)
      breakdown.push({ label: "Score cap", points: W.MAX_SCORE - raw, evidence: "Maximum 100" });
    const importanceScore = Math.min(W.MAX_SCORE, raw);
    const eventType = bond?.eventType ?? top?.id ?? "GENERAL";
    const direction = directions(text, assets, eventType);
    const countries = [
      ["US", /\bus\b|united states|fed|eia|powell/i],
      ["CN", /china|chinese|pboc/i],
      ["IR", /iran/i],
      ["IL", /israel/i],
      ["RU", /russia/i],
      ["UA", /ukrain/i],
      ["SA", /saudi/i],
      ["IQ", /iraq/i],
      ["JP", /japan|boj/i],
      ["GB", /\bu\.?k\.?\b|united kingdom|british|gilt/i],
      ["DE", /german(?:y)?|bund/i],
      ["FR", /french|france|\boat\b/i],
      ["IT", /italian|italy|\bbtp\b/i],
    ] as const;
    const macroImportance = top?.weight ?? 0;
    const assetRelevance = assets.length ? W.ASSET_RELEVANCE : 0;
    const isBreaking =
      explicitBreaking ||
      importanceScore >= W.BREAKING ||
      eventType === "GEOPOLITICAL_ATTACK" ||
      /emergency.*(bank|rate)|unscheduled.*policy/i.test(text);
    return {
      macroImportance,
      assetRelevance,
      breaking: isBreaking,
      alertScore: importanceScore,
      importanceScore,
      assets,
      categories: [...new Set(categories)],
      countries: [
        ...new Set([
          ...countries.filter(([, re]) => re.test(text)).map(([c]) => c),
          ...(bond?.country ? [bond.country] : []),
        ]),
      ],
      direction,
      eventType,
      sentiment:
        eventType === "GEOPOLITICAL_ATTACK"
          ? "risk-off"
          : direction.some((d) => d.direction !== "uncertain")
            ? "mixed"
            : "neutral",
      isBreaking,
      confidence: Math.round(W.SINGLE_SOURCE_BASE + item.sourceReliability * W.SOURCE_WEIGHT),
      summary: item.headline,
      whyItMatters: top?.why ?? "현재 규칙으로 확인된 직접적인 시장 연결이 적어 일반 피드로 분류했습니다.",
      transmission: top?.transmission ?? "명확한 시장 전달 경로를 확인하지 못했습니다.",
      breakdown,
    };
  }
}
// Swap implementations at composition time; Telegram content is never sent to an LLM.
export const analyzer: NewsAnalyzer = new RuleBasedAnalyzer();
