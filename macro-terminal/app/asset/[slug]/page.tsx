import { notFound } from "next/navigation";
import { ASSET_PAGES } from "@/config/assets";
import { Terminal } from "@/components/terminal";
export function generateStaticParams() {
  return Object.keys(ASSET_PAGES).map((slug) => ({ slug }));
}
export default async function AssetPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const asset = ASSET_PAGES[slug];
  if (!asset) notFound();
  return <Terminal assetPage={asset} />;
}
