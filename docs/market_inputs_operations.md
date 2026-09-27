# 운영 시장 확인 변수

이 문서는 동결된 `macro_regime_v2_2026-09-23` 입력을 수정하지 않고, 새 레짐
산출에 사용할 네 개의 일별 시장 확인 변수를 갱신하는 절차를 설명한다.

## 출처와 역할

| 입력 | 출처 | 운영상 지위 | 검증된 제공 기간 |
|---|---|---|---|
| DGS20 | FRED `DGS20` | 공식 | 1962-01-02 이후 |
| ZW | Yahoo Finance `ZW=F` | 보조 | 2000-07-17 이후 |
| SKEW | Cboe `SKEW_History.csv` | 공식 | 1990-01-02 이후 |
| MOVE | EODHD `MOVE.INDX` | 사용권이 있는 벤더 | 2002-11-13 이후 |

ZW는 연속선물이며 롤오버 보정 방식이 명확하지 않으므로 확인 변수로만 쓴다.
MOVE는 기존 TradingView 운영 의존성을 대체한다. 2026-09-22 겹치는 관측에서
기존 동결값 78.5609와 EODHD 종가 78.56이 반올림 범위에서 일치했다. ICE가
설명하는 MOVE 전체 역사는 1996년부터지만 EODHD가 반환하는 이력은
2002-11-13부터다.

## 실행

저장소의 `.env.example`을 `.env`로 복사하고 `FRED_API_KEY`와
`EODHD_API_KEY`를 넣는다. 키는 코드나 설정 파일에 넣지 않는다.

```powershell
python scripts/update_market_inputs.py --full
python scripts/update_market_inputs.py
python scripts/update_market_inputs.py --as-of 2026-09-25
```

첫 실행은 전체 이력을 받고, 이후 실행은 각 파일의 마지막 관측일보다 10일
앞에서 다시 받아 겹치는 날짜를 최신 응답으로 교체한다. Cboe SKEW 파일은
제공 방식상 매번 전체 파일을 확인한다.

출력은 Git에서 제외되는 `data/update_cache/market_inputs/`에 저장한다.

- `raw/`: 제공자별 원천 열을 유지한 CSV와 Parquet
- `market_inputs_long`: `date, series_id, value` 중심의 통합 장기열
- `latest_snapshot`: 네 지표의 최신값과 상태
- `_status`: 기간, 관측 수, 최신성, 출처 등급 및 오류

모델 입력용 `market_inputs_long`은 각 시리즈의 동결 파일 마지막 관측일까지
`data/raw/frozen_baseline/` 값을 유지하고, 그 다음 날짜부터 새 공급자 값을
이어 붙인다. 공급자 원천 전체 이력은 `raw/`에 별도로 보존한다. 이 방식은
Yahoo의 연속선물 사후 변경이나 MOVE 공급자별 과거 차이가 동결된 학습 구간을
바꾸는 일을 막는다. 실제 대조에서 ZW의 2026-09-23 값은 동결 709.25와 현재
Yahoo 708.50으로 달랐고, MOVE는 최근 관측은 반올림 범위에서 일치했지만 일부
과거 날짜는 차이가 컸다.

`as_of` 이후 행은 저장하지 않는다. 최신 관측일이 설정된 허용 영업일 수를
넘으면 `stale`, 요청 또는 정규화가 실패하면 `failed`로 표시한다. 하나가
실패해도 나머지 수집과 상태 파일 저장은 계속하지만, 종료 코드는 1이다.

최신성의 영업일 수는 현재 월요일부터 금요일만 세며 미국 휴일은 별도로
차감하지 않는다. 허용치는 DGS20 3영업일, 나머지 2영업일로 두어 주말과
통상적인 FRED 공표 지연을 수용한다.
