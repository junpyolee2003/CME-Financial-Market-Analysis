import type { Metadata } from "next";
import { PublicNews } from "@/components/public-news";
import "./public-news.css";
export const metadata: Metadata = {
  title: "Public News | Macro Terminal",
  description: "두 공개 채널에서 확인한 게시물의 공식 Telegram 임베드. 수동 확인 시점의 스냅샷입니다.",
};
export default function PublicNewsPage() {
  return <PublicNews />;
}
