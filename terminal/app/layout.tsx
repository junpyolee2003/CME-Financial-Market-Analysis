import type { Metadata } from "next";
import "./globals.css";
import "./integration.css";

export const metadata:Metadata={title:"CME 멀티에셋 터미널",description:"Governed multi-asset research terminal"};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="ko"><body>{children}</body></html>}
