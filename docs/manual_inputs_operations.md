# ISM PMI 수동 입력 운영

ISM 제조업·서비스업 PMI는 자동 수집하지 않는다. 기존 Excel 원본은 수정하지
않고, 새 기준월 값은 `data/manual/pmi_manual_updates.csv`에 추가한다.

```csv
Date,ISM_Manufacturing_PMI,ISM_Services_PMI
2026-09-01,53.2,
2026-09-01,,54.1
```

한 행에 두 값을 같이 넣어도 된다. 같은 기준월이 Excel과 CSV에 모두 있으면
CSV 값이 우선한다. 값은 기준월의 첫날로 기록한다.

## 최신성 판정

파일 수정일이 아니라 파일 안의 마지막 기준월을 검사한다. 월말 이후 제조업은
다음 달 첫 번째 미국 영업일, 서비스업은 세 번째 미국 영업일에 새 기준월 값이
나온다는 운영 규칙을 쓴다. 미국 연방공휴일은 영업일에서 제외한다. 이 규칙은
발표 관례를 코드화한 것이며 ISM 원천 메타데이터가 아니다. 실행은 일말 기준을
가정하므로 발표일 장중에는 발표 후 실행한다.

| status | action | 레짐 입력 사용 |
|---|---|---|
| `ok` | `none` | 사용 |
| `stale` | `manual_update_required` | 제외 |
| `failed` | `manual_update_required` | 제외 |

예를 들어 2026-09-28에는 2026-08 기준월이 최신 기대값이므로 현재 두 Excel은
정상이다. 10월 첫 영업일 이후 제조업 9월 값이 없으면 제조업만 `stale`, 세 번째
영업일 이후에는 서비스업도 같은 방식으로 판정한다.

## 실행과 출력

```powershell
python scripts/update_manual_inputs.py
python scripts/update_manual_inputs.py --as-of 2026-10-02
```

출력은 `data/update_cache/manual_inputs/`에 CSV와 Parquet으로 저장한다.

- `manual_inputs_long`: 해당 실행 시점에 알려질 수 있는 수동 입력 이력
- `_status`: 기대 기준월, 최신 기준월, 상태와 필요한 조치
- `regime_eligible_latest`: 상태가 `ok`인 시리즈의 최신값만 포함

`stale` 또는 `failed`가 하나라도 있으면 상태 파일은 저장하지만 CLI는 종료 코드
1을 반환한다. `regime_eligible_latest`에서 해당 시리즈를 제외하므로 오래된 값을
현재 레짐에 묵시적으로 전달하지 않는다.
