> 2026-09-28 갱신: 실제 대시보드 운용은 [로컬 대시보드](local_dashboard.md)의 `scripts/refresh_dashboard.py` 경로를 사용한다. 아래 구형 CLI는 전체 31개 값을 갱신하지 않는 초기 운영 경로이며 최신 모델 배포용으로 사용하지 않는다. 새 경로는 동결 매크로 결측 행 복원·전 입력 갱신·시점별 빈티지·실행별 불변 기록을 검증한다.

# 운영 레짐 산출

운영 경로는 동결 기준선 `macro_regime_v2_2026-09-23`의 모델 정의와
2009-11~2025-12 보정 표본을 유지하면서, 명시한 기준일에 이용 가능한 입력으로
새 부분월 레짐을 만든다. 동결 재현 스크립트는 과거 기준선의 인증 도구이므로
수정하지 않는다. 운영 경로의 날짜, 파일 경로, 시리즈 매핑과 기대 차원은
`config/regime_operations_v1.yaml`에서 관리한다.

## 실행

```powershell
python scripts/run_regime_operations.py --as-of 2026-09-27
python scripts/run_regime_operations.py --as-of 2026-09-27 --skip-refresh
python scripts/run_regime_operations.py --as-of 2026-09-27 `
  --env-file "C:\path\to\fred.env" --env-file "C:\path\to\eodhd.env"
```

`--as-of`는 필수다. 기본 실행은 시장 입력, 수동 ISM 상태, ALFRED 캘린더를
같은 기준일로 갱신한 뒤 상태가 모두 `ok`일 때만 레짐을 계산한다.
`--skip-refresh`는 이미 저장된 세 입력 상태를 재사용하는 재현·점검 옵션이다.
이 경우에도 상태 파일의 `as_of`가 요청일과 다르면 실행하지 않는다.
키가 여러 비밀 파일에 나뉘어 있으면 `--env-file`을 반복한다. 먼저 읽은 값은
뒤 파일이 덮어쓰지 않는다.

출력은 `data/update_cache/regime_runs/<as-of>/`에 CSV와 Parquet으로 저장한다.
핵심 파일은 `latest_regime`, 전체 해당연도 `regime_history`, 31개 입력의 최신
관측일을 적은 `input_freshness`, 실행 기준과 런타임 버전을 적은
`run_manifest.json`이다. 이 경로는 Git에서 제외된다.

## 날짜와 데이터 경계

- 요청 기준일 이후의 값과 발표일은 사용하지 않는다.
- 실제 스냅숏 날짜는 정상 수집된 시장 입력 중 가장 최근 관측일이다. 휴일이나
  주말이면 요청 기준일보다 앞설 수 있으며 manifest에 둘을 함께 기록한다.
- 동결된 각 시리즈의 마지막 날짜 이전 값은 운영 공급자 값으로 교체하지 않는다.
- 동결 발표 캘린더에 이미 있는 기준기간도 운영 조회값으로 교체하지 않고, 새
  기준기간만 이어 붙인다. 이 규칙으로 194개 보정 관측의 가용일도 고정한다.
- 최신 스냅숏 날짜보다 늦은 관측이 없는 시리즈는 마지막 알려진 값을 이월한다.
  `input_freshness`의 `age_calendar_days`로 이월 폭을 확인한다.
- ISM이 `stale/manual_update_required`, 시장 입력이 `stale/failed`, 또는 ALFRED가
  `failed`이면 레짐 산출을 중단한다.
- 최초 실업수당 청구는 ALFRED의 기준일별 최신 빈티지에서 4주 이동평균을
  계산한다. 이는 운영 입력 조립이며 저장된 원천 ALFRED 파일은 변경하지 않는다.

## 고정하는 것

PCA, K-means 군집 수와 라벨, Economic Engine 식, 결합 규칙 및 보정 종료일은
기준선 설정을 읽는다. 실행 때마다 같은 194개 보정 관측만 적합하며 새 관측은
예측 대상으로만 들어간다. manifest에는 보정 행렬 해시와 Python·pandas·NumPy·
scikit-learn 버전을 남긴다. 라이브러리 버전에 따른 부동소수점·K-means 구현
차이를 추적할 수 있게 하기 위해서다.

동결 스크립트 안의 날짜와 기대값은 기준선 자체를 검증하는 계약이므로 유지한다.
운영자가 바꾸는 날짜·경로·파일명은 운영 설정과 `--as-of`에만 존재한다.
