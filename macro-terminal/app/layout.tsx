import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Macro Terminal | News Intelligence",
  description:
    "Walter Bloomberg and FinancialJuice macro news intelligence. Uses the official Telegram Bot API with authorized channel access.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
