# 데이터 정리 준비 — 분류·삭제 연결 관계·종료 세션 분리 프런트 후보 (Claude 제출, 운영 0)

기준은 운영 고정 제품 `44ab73de`이다. 운영 접속·실제 삭제·배포·세션 제어는 하지 않았다. 운용 중인 LIVE#203·DYNAMIC#94와 서버 감시기에는 손대지 않았다. 확인은 코드 읽기, 격리 로컬 PG(새 임시 DB를 만든 뒤 삭제), MSW 합성 화면 시험으로만 했다. 운영 행 수는 읽지 않았으므로 아래 분류는 **범주 기준**이다.

## 1. 데이터 분류

| 분류 | 대상 | 근거 |
|---|---|---|
| **보존 필수** | `live_trading_session`·`dynamic_session`의 REAL 행. 특히 한도 회원 LIVE203·LIVE215·DYNAMIC94 | 누적 한도의 회원 확인 질의(`TrialCostCap.memberStatuses`)가 행을 찾지 못하면 `NOT_FOUND`로 설정 문제가 된다. 이 질의는 status를 보지 않으므로 soft-delete(DELETED)여도 유효하다 |
| 〃 | `"order"`(REAL LIVE/DYNAMIC 전부), `trade_log`, `position`, `position_cleanup`, `dynamic_sell_settlement`, `order_settlement_discrepancy`, `order_manual_adjustment`, `sell_quarantine_release`, `position_limit_breach` | 한도 매수 행(`TrialCostCap.buyRows`)·정산·잔고 대조의 원장이다. FK는 `order→position`, `position_cleanup→position`, `trade_log→order` |
| 〃 | REAL 세션의 `strategy_log` | 판단 기록. 감시기의 새 구간 판단 수와 과거 근거가 쓴다 |
| 〃 | `paper_trading.virtual_balance`·`order`·`position` 중 **522~587** | 지시. 화면 출력 편차 기록 대상이다. 이번 시험은 522~587에 요청 0건(`requests.jsonl`) |
| 〃 | 설정·기준 표: `risk_config`, `strategy_config`·`strategy_type_enabled`·`strategy_timeframe_enabled`, `account_capital_lock`, `capital_stage_baseline`, `kill_criteria_judgment`, `ruleset_snapshot`, `exchange_maintenance_window`, `nightly_scheduler_config`, `news_source_config`, `llm_*_config`, `discord_channel_config`, `notion_report_config` | 운용 동작과 판정의 입력 |
| **보관 가능** | 522~587 밖의 정지된 모의 세션, PAPER 세션의 `strategy_log` | 운용과 한도에 쓰이지 않는다. 지금은 지우지 않는다 |
| 〃 | `market_data_cache` | 세션 상세 가격 차트(`getChartCandles`)와 모의 평가가 읽는다. 지우면 과거 상세 차트가 비므로 보관한다 |
| 〃 | `candle_data`(hypertable, 보존 정책 없음), `backtest_run`·`backtest_metrics`·`backtest_trade`·`backtest_job` | 백테스트 재현 근거. 삭제는 기존 기능으로 가능하지만 지금 필요하지 않다 |
| 〃 | `daily_health_snapshot`, `pool_equity_snapshot`, `regime_change_log`, `weight_optimizer_snapshot`, `execution_drift_log`, `strategy_signal` | 점검·분석 화면이나 서비스가 읽는다(`pool_equity_snapshot`·`strategy_signal`은 읽는 서비스가 없다) |
| **삭제 후보** | `news_item_cache` 7일 초과분 | 이미 매일 03:00 KST에 자동 삭제된다(`NewsAggregatorService.cleanupOldCache`). 추가 작업 없음 |
| 〃 | `telegram_notification_log`, `discord_send_log`, `notion_report_log`, `llm_call_log`의 오래된 행 | 발송·호출 기록만 담고 운용 판정은 읽지 않는다(설정·보고 화면 조회만). 기간 기준과 내보내기 방식은 운영 행 수를 읽은 뒤 정한다 |
| 〃 | 사용자가 만든 백테스트 실행 | 기존 `DELETE /backtest/{id}`·`/bulk`가 자식 표를 먼저 지운다(FK 안전). 대상 선정은 사용자 몫 |

## 2. 삭제 기능의 연결 관계

| 기능 (화면 → API) | 하는 일 | 확인 결과 |
|---|---|---|
| LIVE 목록 삭제 → `DELETE /trading/sessions/{id}` | **soft-delete**. RUNNING만 거절하고 status=DELETED로 바꾼다. **남은 OPEN 포지션은 매도 없이 CLOSED** 처리한다 | 행·주문·한도 행은 보존되어 한도 불변(PG ①). 다만 진행 중 주문·CLOSING·정리 대기는 확인하지 않는다. 장부상 보유만 닫히고 거래소 보유는 남는다(PG ②) |
| DYNAMIC 목록 삭제 → `DELETE /dynamic-sessions/{id}` | LIVE와 같은 soft-delete. 서버 목록 응답에서 DELETED가 빠진다(상세 GET은 유지) | 같은 위험. 프런트 후보는 '번호로 상세'로 과거 상세를 연다 |
| 설정 › DB 초기화 `LIVE_TRADING` → `POST /settings/db/reset` | **물리 삭제**. LIVE 주문·trade_log·포지션·보조 표, 그리고 `live_trading_session` **전체**(RUNNING·PAPER 포함) | 정리 대기 행이 LIVE 포지션을 가리키면 FK로 전체가 실패한다(PG ③-1). 정리 대기가 없으면 성공해서 **운용 중 203과 회원 215 세션, 회원 주문이 지워지고** 한도 회원 확인이 '없음'이 된다(③-2). DYNAMIC 행은 남는다 |
| 설정 › DB 초기화 `PAPER_TRADING` | 물리 삭제 5문장 | **고정 스키마에 `paper_trading.trade_log`·`strategy_log`가 없어서 첫 문장에서 전체가 실패한다**(④-1). 이 결함이 고쳐지면 522~587을 포함한 모의 기록 전부가 지워진다(④-2) |
| 모의 이력 삭제 → `DELETE /paper-trading/history/{id}`·`/bulk` | 물리 삭제(주문→포지션→세션). RUNNING·CLOSING은 거절 | **ID 범위 보호가 없다** — 522~587도 지워진다(⑤) |
| 주문 취소 → `DELETE /trading/orders/{id}` | 거래소 취소 요청이고 기록 삭제가 아니다 | 정리 범위가 아니다 |
| 캔들·뉴스 소스·백테스트 삭제 | 해당 표만 지운다 | 운용·한도와 연결되지 않는다 |

DB 초기화는 `DB_RESET_PASSWORD`가 있을 때만 작동한다(운영 compose가 환경 변수로 넘긴다. 값이 설정됐는지는 확인하지 않았다). **보존 필수 데이터를 지울 수 있는 경로는 DB 초기화(LIVE·PAPER)와 모의 이력 삭제다.** 실제 정리 전에는 이 경로들을 쓰지 않는 것이 맞다.

**격리 PG 16/16**(`pg_delete_links.py` → `pg-delete-links-results.json`).
- 44ab73de 마이그레이션 95개를 적용했다. 초기화 SQL은 고정 커밋의 `DbResetService.java`에서 문자열을 그대로 뽑았고, 한도 질의는 `TrialCostCap.java`의 원문이 있는지 확인한 뒤 같은 문장을 썼다.
- soft-delete는 Java가 하는 UPDATE를 그대로 재현했다(Java 실행은 하지 않음).
- 모든 경우는 BEGIN…ROLLBACK 안에서 실행했고, 기준 상태로 돌아온 것과 임시 DB 삭제를 확인했다.

## 3. 프런트 후보 — 종료 세션 분리

브랜치 `candidate/session-history-44ab73de`, 커밋 **`8bba0079`**(부모 `44ab73de`). 프런트 5파일만 바꿨고 백엔드·API는 그대로다. 원문 diff는 `frontend-44ab73de-to-8bba0079.diff`.

- LIVE·DYNAMIC 목록 탭: **운용 중 / 시작 전 / 종료 이력** + 상태 불명 + 전체. 각 탭에 개수를 표시한다.
  - 기본은 운용 중이다(DYNAMIC은 종전 '운영·대기'에서 바뀜). 종료 이력은 정지·비상 정지·DELETED다.
- 과거 상세는 유지한다.
  - 종료 이력의 모든 행(삭제됨 포함)은 기존 상세 링크로 연다.
  - '번호로 상세' 입력으로 서버 목록에서 빠진 DELETED DYNAMIC도 연다(화면 이동만, 조회는 상세의 기존 GET).
- `DELETED`는 '삭제됨(기록 보존)'으로 표시하고 제어를 두지 않는다. 종전에는 '상태 불명: DELETED'로 표시됐다. 상세 화면의 같은 배지도 바뀐다(상세에 제어 없음).
- 상태 불명은 종료 이력으로 분류하지 않는다. 기본 탭에서도 개수 경고와 '보기'를 띄운다.
- 저장된 이전 필터를 새 키로 옮긴다: `active`는 운용 중으로, `stopped`는 종료 이력으로.
- REAL·자금 모드 미확인 세션의 삭제 확인창에 "OPEN 포지션은 매도 없이 장부에서만 CLOSED" 경고를 더했다. 제어 기능 자체는 바꾸지 않았다.

**검증**
- `tsc --noEmit` 통과. 바꾼 파일의 eslint 오류 0.
- Playwright(`playwright.session-detail.config.ts`, 포트 3100, 프록시는 도달 불가 주소, MSW 합성): **목록 15 + 상세 30 = 45/45**(`playwright-run.txt`).
  - 새 시험 3건: LIVE 단계 분리·삭제됨·불명 경고·과거 상세·번호 열기, DYNAMIC 종료 이력·번호 열기, 이전 저장 필터 이전.
  - 기존 목록 시험 4건은 탭 이름과 DYNAMIC 기본 탭 변경에 맞췄다.
  - 요청 기록: 45건 모두 `/api/proxy`는 GET뿐이고 외부 요청 0, 522~587 요청 0(`requests.jsonl`).
- 화면: `screens/`(종료 이력·기본 탭·DYNAMIC 종료 이력, 기존 정상·불명 화면 각 1장).
- 전체 회귀·빌드(`next build`, 백엔드 시험)는 하지 않았다.

## 남은 조건

- 배포는 Codex가 검토한 뒤 판단한다. 후보 이미지는 이 브랜치로 만든다.
- 실제 정리 전에 운영 읽기로 각 표의 행 수와 기간을 확인해야 한다. 삭제 후보 로그 표의 기간 기준도 그 결과로 정한다.
- 백엔드 보완 후보는 이번 범위가 아니다. 필요할 때 따로 만든다.
  - LIVE/DYNAMIC 삭제에 진행 중 주문·OPEN·CLOSING·정리 대기가 있으면 거절하기
  - DB 초기화 `LIVE_TRADING`에서 RUNNING 세션과 한도 회원을 제외하거나 기능을 끄기
  - `PAPER_TRADING` 초기화의 없는 표 문장
  - 모의 삭제의 보존 범위 보호
