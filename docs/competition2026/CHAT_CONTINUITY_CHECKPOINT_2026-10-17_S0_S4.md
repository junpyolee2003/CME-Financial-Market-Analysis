최종 검증 코드 **ef767883dce1b8e3b96cb549e091477782036ace**, [CI39030715904](https://github.com/junpyolee2003/CME-Financial-Market-Analysis/actions/runs/39030715904) **4/4 SUCCESS**, trading676+Stage1 29=705, backend245, Next66/type/build, Chromium8, PG9 scripts. 아래 최초 코드61bc43c/CI는 작업 이력이다.

# S0–S4 Work 체크포인트 — 2026-10-17

최신 요청은 `axis-s0-s5-evidence-hardening-20261017` / Draft PR #4. 시작 cb1d41a, 기본 코드61bc43c, CI39030166313 4/4성공. 이번 결과/후속 납품은 [최종 보고서](WORK_S0_S4_FINAL_ACCEPTANCE_2026-10-17.md)와 [25개 고정 게이트](s04/acceptance_results.json), [전체 진척도](s04/progress.json), [이관 CLI](S04_REPRODUCTION_AND_PG_TRANSFER_2026-10-18.md)를 먼저 읽는다.

실제 QA31,809행; 1/5/10/15/60분31809/6356/3175/2116/528; 원본54,000 SHA불변, 충돌5/미완성1격리, CPI2특징/18vintage행/미래참조0. R1 manifest226검증. 원본4301개발행에서12모델 실제 refit,12/12원모델해시 일치. 기술/CFA144outer모델×공통2325=55800고유예측 재현; 실제PG24건일치. 966holdout/2325WFO는 이미 노출, 새로운 독립OOS0.

주요 수정: 기본 core_predict의 과거백필 거부는 유지하고 연구전용 research_predict를 분리해 실제 저장모델 재생 회귀 수정. 관측/발표/가용 미래시각은 연구에서도 차단. 로딩 시 전체 특징 내용해시/월물/시각/유일성 검증. 10/60분 집계와 경계 거부. Gold원문hash/store-time→숫자추출 연동, unit/ambiguous/head-body conflict/late correction/dedup/1~60분 outcome 분리. 미승인/non-PIT/NO_TRADE유지.

37전략연구 재실행, fixed55trade순손익1/2/4배−97/−262/−592USD; 비용별 재선택22trade−71.5/3trade−57.5. CFA60mLogistic2배+68.5도4배−1107.5, 독립수익근거아님.24후보fold-sign/Holm진단0rejection(독립fold가정미검증). 운영채택0.

W2 58강제종료+15오류, W3 9장애통과. 새로운 실제모델 W3유한재생20시점,전부NO_TRADE/주문체결0/STOPPED. 기존W3전체3회는기존증거만재사용. Workoverlay와/tmp동일,최종영속볼륨/24h/역사손상원인미해소, G_INT3 BLOCKED.

S0/S1공식시계·NQ권한/롤·macro receipt 차단. 실제Gold뉴스0/새Forward0/검증NQ분봉0. 전용LS키없음;NQZ26/MNQZ26가격전용CLI실행은외부시세요청0차단영수증. 계좌키대체/계좌조회/주문없음. S5전체raw54000canonical노출ID/12모델해시/프로토콜동결,로컬봉인은외부공증아님.

고정게이트S0~S4=40/60/100/60/80(17/25=68%,가중70%);S2는정의된연구공학게이트한정. S5준비20,S6기존미검증추정45,전체잠정62.5. 이전59.5마일스톤추정과분모가다름. 실제거래준비율아님. approved_models/strategies0, execution_permitted=false, G_INT3=BLOCKED, CLOUD_HOSTING_PENDING_COUPON,10/19자동활성화없음.

다음은허가된LS시장데이터/공식봉정의,Gold원문·수신·수정export,WSL2신뢰볼륨/desktop실측,봉인이후새Forward예측·성숙라벨확보다. 보호브랜치/원본/동결연구/G-INT3잠금은그대로둔다.
