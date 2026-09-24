# CPI 이벤트 반응표 준비 상태

## 현재 상태

2026-09-24 기준 저장소에는 과거 CPI 컨센서스 관측치가 없다. 원래 데이터 수집 범위에서도 경제지표 컨센서스는 제외했다. 따라서 `actual - consensus`를 계산할 수 없으며 CPI 서프라이즈 조건부 반응표를 만들지 않았다.

실제 지수 변화나 전월 변화만으로 표를 만들고 이를 “서프라이즈”라고 부르는 대체 방식도 사용하지 않았다. 이벤트 결과 파일은 생성하지 않고 상태를 `blocked_missing_consensus`로 기록했다.

## 준비한 입력 계약

[`analysis/inputs/cpi_consensus.csv`](../analysis/inputs/cpi_consensus.csv)에 다음 필드가 필요하다.

- 이벤트 ID, 기준월, 발표일, ET 발표시각
- `headline_mom`, `headline_yoy`, `core_mom`, `core_yoy` 중 측정항목
- 같은 단위의 actual과 consensus
- 원출처 URL과 수집시각

컨센서스가 확보되면 원시 surprise는 `actual - consensus`로 계산한다. 표준화 surprise는 충분한 과거 이력이 확보되기 전까지 만들지 않는다. 레짐은 발표일과 같은 날의 사후 정보를 쓰지 않고 발표일보다 엄격히 이전인 최신 레짐을 붙인다.

검증 및 생성 명령은 다음과 같다.

```powershell
.\.venv\Scripts\python.exe .\scripts\build_cpi_event_table.py
```

현재 실행 결과는 `BLOCKED`이며, 빈 결과를 성과표처럼 저장하지 않는다.
