"use client";
import { useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { publicPostUrl, type PublicPost } from "@/core/public-news";

export function TelegramPost({ post }: { post: PublicPost }) {
  const host = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "requested" | "unavailable">("loading");
  useEffect(() => {
    const node = host.current;
    if (!node) return;
    let active = true;
    setState("loading");
    // Telegram's official per-post script renders its own cross-origin iframe.
    // Each instance needs its own data-telegram-post; no source-page HTML is parsed.
    const script = document.createElement("script");
    script.src = "https://telegram.org/js/telegram-widget.js?24";
    script.async = true;
    script.dataset.telegramPost = `${post.sourceId}/${post.messageId}`;
    script.dataset.width = "100%";
    script.dataset.dark = "1";
    script.dataset.color = "A8C780";
    script.dataset.darkColor = "A8C780";
    script.dataset.userpic = "false";
    script.onerror = () => {
      if (active) setState("unavailable");
    };
    const observer = new MutationObserver(() => {
      const iframe = node.querySelector("iframe");
      if (iframe) {
        iframe.title = `${post.sourceId} original post ${post.messageId}`;
        iframe.addEventListener(
          "load",
          () => {
            if (active) setState("requested");
          },
          { once: true },
        );
      }
    });
    observer.observe(node, { childList: true });
    node.appendChild(script);
    const timer = setTimeout(() => {
      if (active) setState((s) => (s === "loading" ? "unavailable" : s));
    }, 10000);
    return () => {
      active = false;
      clearTimeout(timer);
      observer.disconnect();
      node.replaceChildren();
    };
  }, [post.sourceId, post.messageId]);
  return (
    <div className="public-embed">
      <div ref={host} className="public-widget-host" />
      {state === "loading" && <p className="public-widget-status">Telegram 원문 위젯을 불러오는 중…</p>}
      {state === "unavailable" && (
        <p className="public-widget-status">
          위젯이 지연되거나 차단되었습니다. 아래 원문 링크에서 확인할 수 있습니다.
        </p>
      )}
      <a className="public-original-link" href={publicPostUrl(post)} target="_blank" rel="noreferrer">
        원문 게시물 열기 <ExternalLink size={13} />
      </a>
    </div>
  );
}
