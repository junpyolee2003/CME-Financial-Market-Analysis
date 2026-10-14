export const PRIMARY_WORKSPACES = [
  {href:"/", label:"매크로 레짐", id:"macro"},
  {href:"/assets", label:"상품 분석", id:"assets"},
  {href:"/calendar", label:"이벤트 캘린더", id:"calendar"},
  {href:"/trading", label:"MNQ 자동매매", id:"trading"},
] as const;

export const TOP_ASSETS = ["NQ","GC","SI","CL","NG"] as const;
export const TOP_MACRO = ["UST 2Y","UST 10Y","DXY","VIX"] as const;

export const ASSET_FALLBACKS = [
  ["NQ","NASDAQ-100","MNQ"],["GC","금","MGC"],["SI","은","SIL"],["CL","WTI","MCL"],["NG","천연가스","MNG"],
] as const;

