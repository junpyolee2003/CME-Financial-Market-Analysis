"""Find the group chat_id the bot can see, and optionally send a test message.

    python -m src.find_chat           list chats from the bot's recent updates
    python -m src.find_chat --test    send a test message to TEAM_CHAT_ID

Reads BOT_TOKEN from .env and never prints it. Run this while the alert service is stopped:
Telegram delivers each update to one getUpdates consumer.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

from src.config import Secrets

API = "https://api.telegram.org/bot{token}/{method}"


def call(token: str, method: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(API.format(token=token, method=method), data=data,
                                     headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:  # keep the token out of the traceback/URL
        body = json.loads(exc.read() or b"{}")
        return {"ok": False, "error_code": exc.code, "description": body.get("description", "")}


def chats_from_updates(updates: list[dict]) -> list[dict]:
    """Unique chats (newest first) seen in getUpdates, including the bot being added to a group."""
    seen: dict[int, dict] = {}
    for update in reversed(updates):
        for key in ("message", "edited_message", "my_chat_member", "channel_post"):
            chat = (update.get(key) or {}).get("chat")
            if chat and chat["id"] not in seen:
                seen[chat["id"]] = {"id": chat["id"], "type": chat.get("type"),
                                    "title": chat.get("title") or chat.get("first_name") or ""}
    return list(seen.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", action="store_true", help="send a test message to TEAM_CHAT_ID")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    secrets = Secrets()
    if not secrets.bot_token:
        print("BOT_TOKEN이 .env에 없습니다. @BotFather에서 받은 토큰을 BOT_TOKEN= 뒤에 넣으세요.")
        return 2
    token = secrets.bot_token.get_secret_value()
    me = call(token, "getMe")
    if not me.get("ok"):
        print(f"토큰 확인 실패: {me.get('description') or me}. 토큰을 다시 복사해 넣으세요.")
        return 2
    print(f"봇 확인: @{me['result']['username']} ({me['result']['first_name']})")

    if args.test:
        if not secrets.team_chat_id:
            print("TEAM_CHAT_ID가 .env에 없습니다. 먼저 인자 없이 실행해 chat_id를 찾으세요.")
            return 2
        sent = call(token, "sendMessage", {"chat_id": secrets.team_chat_id,
                                           "text": "✅ 알림 서비스 연결 테스트입니다. 이 메시지가 보이면 봇 설정이 끝났습니다."})
        if sent.get("ok"):
            print(f"테스트 메시지 전송 성공 → {sent['result']['chat'].get('title', secrets.team_chat_id)}")
            return 0
        print(f"전송 실패: {sent.get('description')}")
        if "chat not found" in str(sent.get("description", "")):
            print("chat_id가 틀렸거나 봇이 그룹에 없습니다.")
        return 1

    updates = call(token, "getUpdates", {"allowed_updates": ["message", "my_chat_member", "channel_post"]})
    if not updates.get("ok"):
        print(f"getUpdates 실패: {updates.get('description')}")
        if updates.get("error_code") == 409:
            print("알림 서비스가 실행 중이면 먼저 종료한 뒤 다시 실행하세요.")
        return 1
    found = chats_from_updates(updates["result"])
    groups = [c for c in found if c["type"] in ("group", "supergroup")]
    private = [c for c in found if c["type"] == "private"]
    if groups:
        print("\n봇이 속한 그룹 (TEAM_CHAT_ID에 넣을 값):")
        for chat in groups:
            print(f"  {chat['id']}   {chat['title']}  ({chat['type']})")
    else:
        print("\n봇이 본 그룹이 없습니다. 그룹에 봇을 추가한 뒤, 그룹에 /start@" + me["result"]["username"]
              + " 를 보내고 다시 실행하세요.")
    if private:
        print("\n봇과 1:1 대화한 사람 (ADMIN_CHAT_ID 후보):")
        for chat in private:
            print(f"  {chat['id']}   {chat['title']}")
    return 0 if groups else 1


if __name__ == "__main__":
    sys.exit(main())
