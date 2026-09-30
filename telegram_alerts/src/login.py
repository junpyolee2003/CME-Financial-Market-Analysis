"""Issue a Telethon StringSession. The operator runs this by hand; the service never does.

    python -m src.login

Telegram asks for the phone number and login code interactively. The printed string
grants full access to that Telegram account: put it only in .env as SESSION_STRING.
"""
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

from src.config import Secrets


def main() -> None:
    secrets = Secrets()
    if not secrets.api_id or not secrets.api_hash:
        raise SystemExit("API_ID / API_HASH가 .env에 없습니다. my.telegram.org 에서 먼저 발급하세요.")
    with TelegramClient(StringSession(), secrets.api_id, secrets.api_hash.get_secret_value()) as client:
        session = client.session.save()
    print("\n아래 문자열을 .env의 SESSION_STRING= 뒤에 붙여 넣으세요. 다른 사람과 공유하거나 커밋하지 마세요.\n")
    print(session)


if __name__ == "__main__":
    main()
