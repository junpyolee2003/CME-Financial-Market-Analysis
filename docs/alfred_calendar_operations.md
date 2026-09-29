# ALFRED 발표일 캘린더 운영

동결된 2026-09-23 재현 자료는 수정하지 않는다. 운영 갱신기는 11개 지정
시리즈의 전체 ALFRED 빈티지를 공식 FRED API에서 다시 읽고, 기존 캘린더에
없는 기준기간만 별도 운영 캘린더에 추가한다.

대상은 CPIAUCSL, CPILFESL, PCEPI, PCEPILFE, PPIFIS, PAYEMS, UNRATE,
GDPC1, RSAFS, INDPRO, ICSA다.

## 시점 통제

API 요청에는 `realtime_start=1776-07-04`, `realtime_end=<as_of>`를 명시한다.
FRED의 실시간 구간은 양 끝을 포함하므로 실행 기준일 이후 빈티지가 응답에
들어오면 실패 처리한다. 아직 발표되지 않아 값이 없는 기준기간은 캘린더 행을
만들지 않는다.

`first_release_date`는 최초 값이 나타난 ALFRED `realtime_start`다.
`release_time_note`의 08:30 ET·09:15 ET는 발표 관례를 적은 설정 상수이며
ALFRED 원천 필드가 아니다. 월간 지연은 기준월 말일, 분기는 분기 말일, 주간은
기준주 종료일에서 최초 발표일까지 계산한다.

## 동결 구간 보존

`data/raw/alfred/release_calendar.csv`의 `(series_id, date)` 키는 그대로 유지한다.
새 API 결과가 같은 과거 키에 다른 값을 반환해도 운영 캘린더에서 덮어쓰지
않으며, 차이는 `_meta/calendar_overlap_differences`에 남긴다. 새 기준기간만
`calendar_layer=operational_extension`으로 추가한다.

## 실행과 출력

`.env`에 `FRED_API_KEY`가 있어야 한다.

```powershell
python scripts/update_alfred_calendar.py
python scripts/update_alfred_calendar.py --as-of 2026-09-27
```

출력은 `data/update_cache/alfred/`에 저장된다.

- `raw/*_all_releases`: 실행 기준일까지의 ALFRED 원천 빈티지
- `derived/*_first_release`: 원천에서 다시 만든 최초 공개값
- `provider_release_calendar`: 현재 API 응답만으로 재구축한 캘린더
- `release_calendar`: 동결 구간과 새 기준기간을 연결한 운영 캘린더
- `release_calendar_new_rows`: 이번 운영 기준선에 새로 추가되는 기간
- `_meta/calendar_overlap_differences`: 과거 키의 공급원 변화 감사표
- `_status`: 시리즈별 요청·캘린더 행 수와 마지막 발표일

한 시리즈가 실패해도 다른 시리즈와 상태 파일은 저장한다. 실패 행이 하나라도
있으면 CLI는 종료 코드 1을 반환한다. 전체 빈티지를 매번 다시 받는 이유는 신규
발표와 과거 수정이 같은 `realtime_start` 흐름에 함께 들어오기 때문이다. 대상이
11개라 요청 수는 실행당 11건이며 시리즈별 요청 사이에 0.6초 대기한다.
