# Public news snapshot

`/public-news`는 사람이 확인한 공개 Telegram 게시물 목록을 공식 widget으로 표시하는 별도 페이지입니다. 자동 수신기나 운영 뉴스의 fallback이 아닙니다. 화면의 확인 시각과 오래된 snapshot 경고를 유지합니다.

자동 운영 수신은 이제 Telethon/MTProto로 구현되어 있습니다. [README](../README.md)의 사용자 계정 login, test-connection, ingestion run 절차를 사용하세요. Bot API로 외부 채널을 읽지 않습니다.

수동 목록은 `data/public-news.initial.json`이고, `npm run public:publish -- path/to/snapshot.json`으로 검증된 목록을 `.local/public-news.json`에 게시할 수 있습니다. 웹 UI는 자체 API를 3초마다 확인할 뿐 Telegram 채널을 자동 조회하지 않습니다. 이 데이터는 운영 NewsEvent DB로 보내지 않습니다.
