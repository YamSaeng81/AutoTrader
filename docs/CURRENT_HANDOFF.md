# 현재 인계

**12-08 15:25~15:32 운영 읽기 전용 실조회 및 오프라인 연구 완료:**
- **실조회·코드감사:** Flyway V97·보유/미결/정리/정산 0·66세션(`522~587`) RUNNING 63 / STOPPED 3(`576~578` BLAST, 중간 성과 비열람 준수). **주의:** `LIVE #203`이 `12-08 02:10:12 KST` `EXCHANGE_DOWN`(02:12:42 복구)으로 `EMERGENCY_STOPPED`(`20,200 KRW`, 손실 0)이며, 배포본 `581994e6`의 56일 제한시험 보호(`LIMITED_TEST_STRATEGIES`)로 **재기동 불가(409, 의도된 동작)**. `DYNAMIC #95`는 장애 리스너 누락으로 `RUNNING`(15:01 HOLD) 유지. SSH `infra_preflight` 및 `U-4`/`U-9` 코드 감사 통과(`grafana 0.0.0.0:3001` 축소 대상 추가). 운영 변경 0건. [실조회·감사 근거](evidence/live-readonly-check-20261208/README.md)
- **오프라인 전략 연구:** `CMI_V2` 청산 연구 기각([EXIT_EXPERIMENT_REPORT_20261208.md](EXIT_EXPERIMENT_REPORT_20261208.md)) · `DAILY_SMA20` 일반 알트 확장 기각([DAILY_SMA20_EXPANSION_REPORT_20261208.md](DAILY_SMA20_EXPANSION_REPORT_20261208.md)) · `DAILY_SMA20 + A1_D` 미관측 대형주 12종 검증 기각 `REJECT_OR_HOLD_KEEP_CURRENT_203`([DAILY_SMA20_LARGECAP_REPORT_20261208.md](DAILY_SMA20_LARGECAP_REPORT_20261208.md)). 운영 반영/코드 수정 0건.

**12-07 16:20 첫 H1 실제 확인:** 16:15 유한관측 63표본/읽기오류0 정상종료. 상시 #95 주/보조 생존·임대유효(갱신79/실패0), #203/#95 RUNNING·새주문/보유/미결0. 16:01 XRP/NEAR/DOGE/XPL/ONDO 5실제평가·원장5행/전부 점수미달 HOLD. STABLE(74<100) 이력부족·WLFI(4칸)/BSV(10칸) 결측 3종은 평가제외로 정상 HOLD와 분리. 12칸 41줄 직접검증·입력경보/N03🔴 유지·추가운영변경0. [관측/원인/원문](evidence/postdeploy95-result-20261207/README.md)

**12-07 15:40 운영 반영 인계:** `581994e6`/BE `60c5da7d`·V97·평가원장 활성으로 실제 배포/재기동 완료. #94 STOPPED(기존 주문 12341/12344 보존), 새 #95 REAL 1만원/H1 15:37 RUNNING·#203 RUNNING. 한도 50,000/옛 #94 회원·사용액 유지. C1 승계는 이번 배포 차단 해제·미실행. [실제 결과·다음 회수](evidence/evaluation-deploy-20261207/DEPLOYED.md)

**12-07 월요일 재개(미완료 참고):** C1 과거 소비 원문 핀 일치 회수·C4 zip 직접 검증(1644/실패0/skip140) 완료, 전체 C1 승계 러너 연결은 미완료·미배포. [근거와 미완료](evidence/monday-resume-20261207/README.md) · [Claude 별도 후속/미전달](evidence/monday-resume-20261207/CLAUDE_NEXT.md)

## 현재 접점 (12-08 15:25~15:32 KST 마지막 실제 확인 기준)

| 접점 | 확인된 상태 · 기준 |
|---|---|
| 서버 소스·이미지 | `581994e6` / Flyway V97 활성 · 서버 `docker-compose.prod.yml` SHA-256 `338d8a15…15bf` · 백업 `Dec 8 09:14` 정상 |
| 최신 실제 읽기 | 2026-12-08 15:25~15:32 KST (`evidence/live-readonly-check-20261208/README.md`). 그 이후 구간은 미관측 |
| 실거래 세션 | **#203** (`DAILY_SMA20`/BTC) **`EMERGENCY_STOPPED`** (`02:10:12` `EXCHANGE_DOWN`, `20,200 KRW`) · **#95** (`CMI_V2`/H1/1만원) **`RUNNING`** (`15:01` HOLD) · 보유·미결·정리·정산 0 |
| 66세션 (`522~587`) | `RUNNING 63`, `STOPPED 3` (`576~578` BLAST). 중간 성과 비열람 유지 |
| 인프라·노출 | 외부 DB 접속은 사용자 PC DBeaver 1곳(`220.118.247.90`). `5432`/`8080`/`3001(grafana)` `0.0.0.0` 개방 확인. 5개 이미지 `RepoDigests` 확보([INFRA_HARDENING_PLAN_20261208.md](INFRA_HARDENING_PLAN_20261208.md) §5) |
| 종합 검토 기록 | [PROJECT_REVIEW_20261208.md](PROJECT_REVIEW_20261208.md) (검토 기록이며 운영 승인·작업 규칙 변경 아님) |

## 계속 남기는 한계

- 현재 한계·제품 보완은 [현재 계획](LIMITED_LIVE_TEST_PLAN.md)의 미완료 목록을 따른다. 개발 완료 주장과 총괄 수용을 구분한다.
- 휴대폰 실제 수신, 옛 컨테이너 약 12:42~13:48 로그, 11-09 장애/관측 공백 원인은 해소로 바꾸지 않는다.
- 기존 66세션의 중간 성과 비열람과 T0·판정 기준을 유지한다. 새 전향 모의·A/B의 T0는 아직 없다.
- 세션587 중간 성과 출력은 비열람 편차다. 판단에 쓰지 않으며 후속 요청·출력에서 522~587을 제외한다.
- 세션 안 대기만으로 다음 회차 자동 실행을 보장하지 않는다. 미관측 구간을 감시로 기록하지 않는다.

## 이전 인계 찾기

- **2026-11-23~12-07 누적 인계 원문:** [CURRENT_HANDOFF_ARCHIVE_20261208.md](CURRENT_HANDOFF_ARCHIVE_20261208.md)
- **이전 날짜 인계·이력:** [11-12 아침 인계](OVERNIGHT_20261111_HANDOFF.md) 등 날짜가 붙은 파일은 당시 기록이다. 지난 실행 실패·정정·근거는 각 `evidence/` 폴더와 [PROGRESS 보존본](PROGRESS_ARCHIVE_20261112.md)에 남아 있다.

이 문서를 갱신할 때는 실제 마지막 읽기와 제출/수용 근거만 바꾸며 긴 판정 전문을 앞에 쌓지 않는다.
