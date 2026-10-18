# Work12 실제 데이터 인벤토리

완료1분 입력 1,048,575, 일봉 6,972. 시간대 ET→UTC, 중복/공백/일봉 오류/수집 coverage는 data_manifest.json 참조.

| Axis/Stage | 실제 재사용 | 한계 |
|---|---|---|
| S0/S1 | NQ CSV/UTC/완료5·15분봉/공백·롤 차단 | 계약·공급자 START 명세 미인증 |
| S2 | 원본 기술 후보·가격 특징·ML·CFA 코드/새 causal 피처 | 수익성 승인 아님 |
| S3 | 실제 역사 Telegram2채널·Gold 변환 계약 | 실수신 timestamp/collector uptime 없음 |
| S4 | 기존 ATR/확인·1계약/리스크 비교, 새순차엔진 | 원본 Work10 및 Forward 불변 |
| S5 | 실제 학습·WFO·비용·재현 | 기노출 후향평가, 신규 독립 Forward 아님 |
| S6 | Work10 SDK/이관 규격 기준 | 새 joblib 포트/호스팅 미실증 |

## 파일 해시

| 파일 | bytes | SHA256 |
|---|---:|---|
| data/raw/alfred/CPIAUCSL_first_release.csv | 28147 | `dabdc142e531a22ad897beac9fabb40eaf761052b64bc5d2be6bd3a8b02cc404` |
| data/raw/alfred/CPILFESL_first_release.csv | 24366 | `57be3ee1bce19d6e49651014c13e6db5079e3df8b597c7388d48d7f826bfd97b` |
| data/raw/alfred/GDPC1_first_release.csv | 9729 | `ed21f58ee69600f1de763f53186a5fdd321d253b63cfc80767a513f3c8a59cba` |
| data/raw/alfred/ICSA_first_release.csv | 99732 | `99602ce322e50b87c317091fbc7b31c492fc7ea3a6b446d475443ec98d77f968` |
| data/raw/alfred/INDPRO_first_release.csv | 38212 | `8b59e980f5956dbb8ed79a43197c6147834041f690a551e1a4fe3048cb12e5f8` |
| data/raw/alfred/PAYEMS_first_release.csv | 33125 | `e4c071977e83ba888c8c3bb054b986cb68d3ffea9f6313314b77d474d799c3b8` |
| data/raw/alfred/PCEPILFE_first_release.csv | 24098 | `d28cf5a4126d70d8687113af1f08a5d67b75ec21bfd88c133b1f2ecd2dc3d089` |
| data/raw/alfred/PCEPI_first_release.csv | 24090 | `d820ea55e38deb97832692c091a1f2fddb114fd6abac3a65c1ed5c37733f2185` |
| data/raw/alfred/PPIFIS_first_release.csv | 6001 | `042e5a63303737f60a8c30cb4f35f277aa781650543e422af9c2ad2505f7e9d0` |
| data/raw/alfred/RSAFS_first_release.csv | 13342 | `0531112bd682445132c55701eafc749bf524e5e7a71ac44055377e819ec5d7f3` |
| data/raw/alfred/UNRATE_first_release.csv | 25508 | `4379a9495c358f91c2520e03c1c801e56aeb0d57d0512ab3df75f031474b40e1` |
| data/raw/cftc/tff/NQ_209742.csv | 702167 | `d356d936ba561dc46a0ad729fd10c984a0b3415fe7b1734d628dcb65bfde1214` |
| data/raw/fred/BAMLH0A0HYM2.csv | 13453 | `b4d55194e2cbc509d2c623ca0e6a1ed8c5c110794a7362b22ad55013a7299e2e` |
| data/raw/fred/DFF.csv | 444648 | `4b9737f79cae2e577a36be1104b19a4f8f6d63f4b60bf4556eee6b1de6241a94` |
| data/raw/fred/DGS10.csv | 283956 | `a90ac41a65e9b8a236ddbd3b06a9824d74845c407f9982edb2884c309a014831` |
| data/raw/fred/DGS2.csv | 220817 | `97c7a79a8975078415191151be1f9926727bde69220be6650440bec725206bc1` |
| data/raw/fred/DTWEXBGS.csv | 109142 | `42513d0d1d67c4427c76abe613f38259a50db042aed8ad053ee2d28f506039ea` |
| data/raw/fred/T10YIE.csv | 103640 | `8312e0397bd4d71b06f6a738380407a9d1e913e21841acc073958b4337e90b29` |
| data/raw/fred/VIXCLS.csv | 169949 | `f1ca2782757c9ba437a605940b257fec0ee0570f3d6c4ca5de27aed10aef0553` |
| data/raw/nq/VXNCLS.csv | 259961 | `85c7c8f9ba155018e834aace03a4d2cdd8f6074b3da0e92d1eaec08a2f9e532c` |
| data/raw/nq/WALCL.csv | 51389 | `37c1dbe974f7adf1d9c2320e50ef40aa9945032d92fa3dae88709af3d579a9c8` |
| handoff/MANIFEST_SHA256.json | 4302 | `1bb1ea0c5b083b48100102cab4a60b5941585e2894dd194dd75719f58c76174f` |
| handoff/WORK12_INSTRUCTIONS_KO.md | 16219 | `63f3b2e16245a835e78061352dca915f13f42002496f46fe52279699a8a45edc` |
| market/daily_1.csv | 131326 | `b524804c8c46af044279723609d69cb8b620542c5e6f723d3cd352fe04011e5d` |
| market/daily_2.csv | 348224 | `393903bd4330b2e6395b1e0bc18efd2378cc708e37b1e25c7265b1114b23dfa3` |
| market/daily_3.csv | 149256 | `bcd289473b80653e74a0d7c7a138ec805ad9e9bdd81fd8a13252e05533ee9200` |
| market/nq_1min_2022_2025.csv | 72522264 | `1577e60a7feab411e49da7a56c7052a64738cd1757cfd60aa11fd783ff43b60b` |
| news/history/WalterBloomberg_2022_2025.jsonl | 7199995 | `b84dfa7ee1e50f1b42d7c5e57df89ac0d6718fb1ef950e39b13f41be32b1eaae` |
| news/history/financialjuice_2022_2025.jsonl | 15351249 | `06ad5a026000117735bf0001b3935c10ca116d0e5bf1431e4cdd19dddd0a9357` |
| news/telegram_2023_2025_two_channels.zip | 4551997 | `0e70d78bf19d23273f1bb764871b01929681709280479e6353c3753ca7039b05` |
| news/telegram_2026_oct_group_export.json | 4037698 | `a4dfd56fab60c0ea818b95a43d7a5898318ec4e9f3c09b6e85fd1acde33daf6d` |
| news/telegram_2026_oct_group_photos.zip | 3678697 | `440aaa2faae76c41ff3198f4b6f45fab7bcf28d0c93f5641d03673cac48be821` |
| news/telegram_2026_oct_news_candidates.csv | 1055076 | `5bc65de7b8030492d8fd636abdbf0e178560c1f30543121192700da9d73c60a0` |
| news/telegram_2026_oct_photo_links.csv | 15261 | `e59df4ca0ee8a3ef59079b96578d4cdf01d886ea345b95bb9ce8526c12430119` |
| research/MNQ_Research_Training.zip | 112532 | `8d44ea27a5e7b9dbd1e5914d1e86d67ece09b2e076be873a9f58af3b38a9fac9` |
| research/README_review_KO.md | 3455 | `3ae4100532c39aeaf332703987c69453e884e703dcd6d04d04966947443c93ed` |
| research/Work11_ABC_News_PFD_Research.zip | 407564 | `75763ec3d336cfe743a25ab62f62f501b01e0b5fe9b9076a96d1d246159daf26` |
| research/Work11_ABC_Price_Research.zip | 79985 | `3e3dfb0df8f16e271d51df3ab0517689ce3c1ac79798962d1d6b2769a24a948a` |
| research/Work11_ABC_Sequential_Research.zip | 228351 | `ff3ed004f61b040575910ef69b8c8e1a22d036b1d5005a3e9dfd1afa89ef383b` |
| research/Work11_Comprehensive_Reproduction_Audit.zip | 100834 | `54f24a29047f60c657bd26cf3131211156a25f11ee54631ed8e03c013c29148b` |
| research/Work11_Regime_DailyRisk.zip | 88766 | `093c361d189a91edb292ac18b46fac58781be03a0bd6219ae1653b96a31ce1c2` |
| research/Work11_Telegram_News_Normalized.zip | 7946604 | `13d1c2a2f345e5eeb32e37a1f0c973a26ac3170729be4d1c4235187fce5190d7` |

## 제외·미확보

- 2026 October Telegram text/photos: NO_2022_2025_PRICE_OVERLAP; private group identifiers excluded from features/reports
- FNSPID/FinBERT: NOT_AVAILABLE; no downloaded dataset/approved local pretrained weights
- LS actual live Forward/Gold user SQLite: PROTECTED_NOT_ACCESSED; no synthetic historical receipt
- actual bid/ask, dated MNQ contracts and verified roll adjustments: NOT_AVAILABLE
- Other current-only fundamental/earnings snapshots and unrelated commodity series: No aligned historical vintage/target relevance; not silently merged into past MNQ labels
