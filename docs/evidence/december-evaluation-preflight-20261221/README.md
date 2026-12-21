# 12월 말 종합 평가 1-SSH 읽기 스크립트 사전 점검 (2026-12-21)

- 대상: `scripts/ops/report_december_evaluation_prod.ps1` (415줄, 이번 작업에서 수정하지 않음)
- 시험: `scripts/ops/test_december_evaluation_report.ps1` (신규, UTF-8 BOM, Windows PowerShell 5.1)
- 판정: **오프라인 시험 34/34 PASS, 실제 SSH 0회.** 운영 DB·서버에는 읽기 접속도 하지 않았다.
- 상태: 제출. 실제 운영 실행(12-29~31)은 운영자가 승인 범위 안에서 따로 진행한다.

## 1. 스크립트 목적과 구성

12월 평가 구간(기본 KST 2026-12-01 00:00 ~ 2027-01-01 00:00)을 SSH 1회, `BEGIN TRANSACTION READ ONLY; … ROLLBACK;` 트랜잭션 1개 안에서 읽어 집계한다. 공통 실행 경계 `scripts/ops/lib/ops_exec_guard.ps1`을 쓴다. 이 경계는 base64로 본문을 보내 `/tmp` 임시 파일로 실행한 뒤 지우고, `-TestMode`에서는 운영 호스트를 차단하며, 결과를 no-BOM UTF-8로 저장한다.

| 섹션 | 내용 | 주요 테이블 |
|---|---|---|
| [1/7] | 12월 실거래 세션 전수(LIVE + DYNAMIC REAL, 정지·무거래 포함), 포지션 상태 건수 | live_trading_session, dynamic_session, position |
| [2/7-A] | 포지션 실현 손익·수수료, 자연/강제/기타 청산 분리, 평균 보유 시간 | position |
| [2/7-B] | 주문 체결 금액·수수료, 미결 주문·정산 대기 건수 | "order" |
| [3/7] | FD02 자금 원장 체인 정합성(첫 before + Σdelta − 마지막 after) | capital_ledger_event |
| [4/7] | FD03 자산 곡선, 최대 낙폭, 판정 안 된(judged=false) 공백 | session_equity_snapshot |
| [5/7-A/B] | FD13 판단 흐름, 체결 드리프트(평균·중앙값·최대 미끄러짐) | strategy_log, execution_drift_log |
| [6/7-A/B/C] | 전향 모의 3트랙: H1 A/B(#607..624), Arm C VT(#625..633), Alpha #6(#634..637) | paper_trading.virtual_balance, paper_trading.position |
| [7/7-A/B/C] | 운영 건전성, 12월 KRW-BTC 단순 보유 기준선, 보호 66세션 상태 건수 | daily_health_snapshot, market_data_cache, paper_trading.virtual_balance |

**보호 66세션(PAPER #522..587) 가드:** [6/7] 세 트랙의 paper_trading 조회 10곳에는 모두 세션 ID 범위 조건과 `NOT BETWEEN 522 AND 587`이 함께 걸려 있다. 보호 범위를 직접 읽는 곳은 [7/7-C] 한 곳뿐이며, `SELECT status, count(*)`만 조회한다(성과·금액·손익 열 0개).

## 2. 오프라인 시험 결과 (실제 SSH 0회)

명령: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/test_december_evaluation_report.ps1` → exit 0, `PASS 34 / FAIL 0`, 0.72초(프로세스 포함 0.93초).

| 영역 | 확인 내용 | 건수 | 결과 |
|---|---|---|---|
| 1) BOM·파서 | 두 파일의 BOM, PS 5.1 `Parser.ParseFile` 오류 0건 | 4 | PASS |
| 2) 파라미터 | 잘못된 형식, SQL 인젝션 시도(`'; DROP TABLE--`, `' OR '1'='1`), 끝 개행 우회 시도 거절, 시작 ≥ 끝 거절(같음·역순), TestMode에서 `yhpapa.iptime.org` 및 끝에 점을 붙인 형태 차단 | 8 | PASS |
| 3) DryRun | 함정 ssh.cmd를 둔 상태에서도 호출 0회, SavePath no-BOM UTF-8 = ScriptText | 2 | PASS |
| 3a~3g) SQL 계약 | READ ONLY/ROLLBACK 각 1회, 변경 구문(INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/CREATE/GRANT/COMMIT) 0건, 13개 섹션 헤더와 순서, [6/7-A/B/C] 가드 수 ≥ paper_trading 조회 수, [7/7-C] 금지 열 0건, `BETWEEN 522 AND 587`(NOT 없음)은 [7/7-C]에서만 사용, FD02/03/13/05·BTC 테이블 포함, 사용자 지정 기간과 기본 기간 치환, `/tmp` 임시 파일 정리 명령 | 19 | PASS |
| 4) 가짜 ssh.cmd | `-TestMode` + `CAT_OPS_TEST_BIN_DIR` 임시 폴더, PATH 앞에 추가한 뒤 finally에서 원래대로 복원. 정상 시 stdout·인자(`-p 2222 tester@fake-host.invalid`)·SavePath 저장 확인, exit 1이면 예외, 시험 폴더 밖의 ssh는 차단 | 3 | PASS |

## 3. 12월 말(12-29~31) 운영자 실행 안내

저장소 루트에서 Windows PowerShell 5.1로 실행한다. 운영 접속 정보는 기본값을 쓰거나 `PROD_SSH_HOST/PORT/USER` 환경 변수로 준다.

1. 오프라인 시험: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/test_december_evaluation_report.ps1` → `FAIL 0` 확인. 실패하면 멈춘다.
2. DryRun 사전 점검(SSH 0회):
   `.\scripts\ops\report_december_evaluation_prod.ps1 -DryRun -SavePath docs\evidence\december-evaluation-20261231\dryrun_script.sh`
   → `[PASS] … DryRun 완료 (SSH 호출 0회)`가 나오고, 저장된 본문의 평가 구간이 의도한 기간인지 확인한다.
3. 본 실행(SSH 1회, 읽기 전용):
   `.\scripts\ops\report_december_evaluation_prod.ps1 -SavePath docs\evidence\december-evaluation-20261231\report.txt`
   - 12-31 23:59 이전에 실행하면 마지막 날의 일부가 빠진다. 월말이 지난 뒤 다시 읽을 때는 `-PeriodEndKst "2027-01-01 00:00:00"`(기본값)을 그대로 둔다. 중간 실행이라면 저장 파일 이름에 조회 시각을 넣는다.
   - `ERROR`나 `exit≠0`이 나오면 다시 실행하지 말고 출력과 저장 파일을 보존한 채 멈춘다.
4. 결과는 `docs/evidence/december-evaluation-20261231/README.md`에 짧게 정리하고 체크섬을 남긴다. 보호 66세션은 [7/7-C]의 상태 건수만 인용한다.

## 4. SQL 정적 리뷰 소견 및 후속 반영

V100~V103과 관련 이전 마이그레이션(V13, V44, V51/52, V65, V73, V74, V81, V83 등)의 열 이름을 대조했다. **참조한 열과 테이블은 모두 존재했고, 문법 오류는 발견하지 못했다.** psql `-v`로 넘기는 기간 값은 정규식(`\z`)과 `ParseExact` 두 단계로 검증되므로 인젝션 경로는 없다. 다만 실제 DB에서 실행해 보지는 않았으므로 문법 확인은 정적 수준이다. 리뷰 소견 중 6건은 즉시 반영했으며 나머지 6건은 해석 시 유의 사항으로 유지한다.

- **즉시 반영 (6건):**
  - `[1/7]` 불필요한 3번째 조건 제거 → 평가 구간 이전 시작·구간 중 정지된 세션까지 전수 포함
  - `[2/7-A]` `closed_fee_krw`(CLOSED 모집단 일치)와 `all_fee_krw` 분리 출력
  - `[3/7]` `null_anchor_cnt` 컬럼 추가로 NULL 앵커와 정합성 오차 구분
  - `[4/7]` `AND granularity = 'M1'` 필터 명시
  - `[6/7]` Track A/B/C 모두 `p.opened_at < p_end_kst` 상한 적용 (월말 이후 재현성 확보)
  - 파라미터 정규식 `$` → `\z` 보강 및 `verify_release_gate.ps1` G8 자가시험 목록에 `test_december_evaluation_report.ps1` 통합
- **해석 유의 사항 (유지):** [3/7] `vs_session_avail`은 현재 잔액 기준 / REQUIRES_NEW 커밋 순서 유의, [2/7-A] OPEN/CLOSING 미결 점검 포함, [1/7] vs [2/7-A] `closed_cnt` 정의 차이, [6/7-B] Arm C 축소 임계값 `0.79` 상수(VT 2.5% 설계 기준), [5/7-B] `slippage_pct` side별 부호, 기본 호스트 운영 대상(승인 범위 내 실행).
