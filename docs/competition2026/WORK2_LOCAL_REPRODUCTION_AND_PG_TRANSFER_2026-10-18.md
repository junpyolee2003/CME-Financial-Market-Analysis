# Work2 — 기존 PC 비밀정보를 옮기지 않는 실행 및 10/18 이관

## 공통 경계

Draft PR #4 브랜치의 최신 코드를 기존 프로젝트에서 사용한다. `execution_permitted=false`, 승인0, G_INT3 BLOCKED를 확인한다. 아래 명령은 시장 데이터/로컬 파일/오프라인 QA에 한정된다. 계좌·주문 API나 실시간 주문 노드를 실행하지 않는다. `.env`, OAuth 응답, 세션, DB 접속정보를 패키지에 포함하지 않는다. 새 수집 DB와 시험 원장은 원본과 별도다.

## 1. Windows 기존 NQ 관측 재사용과 제한된 추가 수집

기존 VS Code 프로젝트 루트, 기존 Python 환경에서 실행한다. PowerShell 실행기의 실제 Windows 실행은 Work에서 검증하지 못했다. 제한된 Python 수집 핵심은 회귀 시험했다. 설치가 필요한 경우 기존 프로젝트의 `requirements-mnq.txt`를 사용한다.

```powershell
powershell -File scripts/work2_capture_local.ps1 -ExistingNqProbe "data/runtime/competition2026/nq_o3103_existing.json" -OutputRoot "data/runtime/competition2026/work2_capture"
```

`ExistingNqProbe`는 **이미 성공한 실제 JSON의 경로**로 지정한다. 이 원본이 없으면 옵션을 생략한다. NQ 기본20페이지(페이지180 이하), MNQ 최근2페이지만 새로 요청한다. 54,000분봉 재수집/틱 재검증은 하지 않는다. 오래된 probe에는 후속 커서가 없으므로 importer는 커서를 만들지 않는다. 다중 페이지 수집기가 받은 실제 커서만 재시작에 쓴다. latest 페이지와 기존 probe가 겹치면 최초 원본은 유지하고 변경은 격리한다.

```powershell
powershell -File scripts/work2_capture_local.ps1 -OutputRoot "data/runtime/competition2026/work2_capture" -Resume
```

이미 EXHAUSTED면 재시도하지 않는다. 새 최신 캡처가 필요하면 `-Resume`을 생략한다. 해당 경우에도 기존 더 깊은 backfill 체크포인트는 보존한다. NQ/MNQ 개별 커서 상태가 다르면 필요한 종목만 Python CLI로 실행한다.

```powershell
python scripts/work2_capture_history.py --symbol NQZ26 --out data/runtime/competition2026/work2_capture/nq --pages 20 --resume
```

코드가 키 부재·공급자 오류·페이지 정체·계약 불일치를 보고하면 중단하고 원장을 보존한다. 키를 Work/GitHub에 복사하지 않는다. `sanitized_*.json`과 비교 결과만 검토/전달한다. 원본 응답의 SHA와 정규화된 가격 export SHA는 서로 다른 해시다. 수신 시각을 과거 봉 시각으로 바꾸지 않는다. 비교 결과는 Chicago END **가설**이며 공식시각·실시간 basis·연속선물 인증이 아니다.

## 2. 기존 MNQ와 매크로 자료 검증

원본 ZIP을 별도 폴더에 해제한 `release/mnq_axis1_1m.csv.gz`를 사용한다. 원본 SQLite를 열어 수정하지 않는다.

```bash
python scripts/work2_clock_receipt.py --mnq /path/release/mnq_axis1_1m.csv.gz --out new_clock_receipt.json
python scripts/work2_capture_macro.py --out new_public_macro_capture
python scripts/work2_publication_audit.py --capture new_public_macro_capture --out new_publication_audit.json
```

새 HTTP 수신은 실행 당시의 수신이다. 예전 발표 최초 수신으로 되돌리지 않는다. 문서 파서는 BLS embargo와 USDL 빈티지만 추출한다. Fed 일정/H15의 단일 공개/수정시각은 자동 인증하지 않으며 숫자 모델 특징을 임의 생성하지 않는다.

## 3. 허가된 실제 Gold 내보내기

기존 읽기 전용 SQL 또는 Gold 운영자가 이미 허가한 파일을 사용한다. Work가 Telegram 로그인이나 PostgreSQL 연결을 새로 시도하지 않는다. Gold의 `NewsItem` 원문 포함 export는 로컬에만 두고, 기존 converter로 본문 없는 JSONL을 만든다.

```bash
python scripts/export_gold_news_to_bridge.py --help
python scripts/audit_gold_news_bridge.py --input authorized_gold_bridge.jsonl --asof 2026-10-18T00:00:00Z --out new_gold_audit.json
python scripts/work2_news_reactions.py --gold authorized_gold_bridge.jsonl --mnq /path/release/mnq_axis1_1m.csv.gz --asof 2026-10-18T00:00:00Z --out new_news_reactions.json
```

`--asof`는 실제 평가 시각으로 지정한다. export가 없으면 `--gold`를 생략하면 실제 뉴스0/BLOCKED 결과를 만든다. 뉴스 정정·기밀 필드·잘못된 source시각이 있으면 묵인하지 않는다. 가격과 겹치지 않는 뉴스의 수익률은 결측이다. 기사 개수·수정 버전을 독립 표본 수로 사용하지 않는다. 중요도·방향 텍스트는 검증된 확률이 아니다.

## 4. WSL2 ext4 저장소 수용

기존 W3는 POSIX `fcntl`을 사용하므로 **Windows 네이티브 Python에서 실행하지 않는다.** WSL2 Python3.12에서 저장소가 ext4인 경로를 사용한다. `/mnt/c` NTFS/overlay/tmpfs를 ext4 대상이라고 표시하지 않는다. 유료 자원을 생성할 필요가 없다.

```bash
mkdir -p "$HOME/cme-evidence"
findmnt -T "$HOME/cme-evidence" -o TARGET,FSTYPE,SOURCE,MAJ:MIN
python -m services.trading.bplus.w2.faults --out "$HOME/cme-evidence/new-w2-faults"
python -m services.trading.bplus.w3.faults --out "$HOME/cme-evidence/new-w3-faults"
python scripts/work2_durability.py --target "$HOME/cme-evidence" --seconds 86400 --interval 60
```

`$HOME`는 변경하지 않는다. 대상 폴더는 먼저 존재해야 한다. fault 출력 폴더는 매번 새 경로여야 한다. soak는 계획·실측 경과·중간 무결성·감사 chain을 기록하고 QA snapshot을 **새 경로**에 복원한다. 중단하려면 생성된 `work2_soak_<id>/STOP` 파일을 만든다. 실패 시 DB를 초기화/자동 복구/자동 재시도하지 않는다. 24시간 완료 플래그는 실제 단조시계 경과가86400초 이상인 경우에만 가능하며, 완료돼도 G_INT3는 자동 해제하지 않는다. 기존 W1/W2 손상 원인 및 호스트 재부팅 내구성은 별도 근거가 필요하다.

Work 재현용 짧은 대조는 다음처럼 **명시적으로 비적격** 옵션을 사용한다. 최종 호스트 성공으로 합산하지 않는다.

```bash
python scripts/work2_durability.py --target /existing/work/output --seconds 180 --interval 15 --work-control
```

## 5. 10/18 ProgramGarden 오프라인 이관

1. 최신 Draft #4 코드 및 `requirements-programgarden.txt`의 SDK2.6.5를 별도 Python3.12 환경에 설치한다. 모델은 저장본만 사용하고 재학습·승격하지 않는다.
2. `scripts/validate_w2_hybrid.py`, `scripts/validate_w3_hybrid.py` 및 기존9개 ProgramGarden 검증 스크립트를 실행한다. Work/CI PASS는 PC에서 가져오기 완료를 뜻하지 않는다.
3. 기존 W3 handoff exporter/검증기로 원본 model/decision/feature 해시, MNQ ONLY, broker_kind=FakeBroker 및 실행 false를 확인한다. 임의 가격·승인 파일을 만들지 않는다. 기존 스키마/PG 문서 `S04_REPRODUCTION_AND_PG_TRANSFER_2026-10-18.md`와 `PROGRAMGARDEN_HANDOFF_2026-10-18.md`를 유지한다.
4. 데스크톱에서는 계좌/주문 노드 없이 오프라인 CodeNode/loopback 하이브리드만 검증한다. 새 테스트 원장으로 NO_TRADE/STOPPED, RiskGate, 중복 차단·재시작 및 stop-first를 재현한다. PC 실제 이관/수용 결과는 아직 BLOCKED다.
5. 로컬 첫 수신·새 미노출 데이터의 custody는 기존 S5 사전등록/노출 원장을 사용한다. 기존966holdout/2325WFO/이번 과거 backfill을 독립 Forward로 재명명하지 않는다.

클라우드 쿠폰·호스팅·실제 주문 기능 활성화는 이 이관의 완료조건이 아니다. 상태는 `CLOUD_HOSTING_PENDING_COUPON`, 실행 잠금 유지다.
