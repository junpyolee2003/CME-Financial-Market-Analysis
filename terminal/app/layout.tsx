import type { Metadata } from "next";
import "./globals.css";
import "./integration.css";

export const metadata:Metadata={title:"CME 모의투자 대회용 대시보드",description:"Governed multi-asset research terminal"};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="ko"><body>{children}</body></html>}
