# 프런트엔드 1차 제출 — 간결한 LIVE·DYNAMIC 상세 (FE01·FE02·FE03 첫 묶음)

**상태: 후보 제출, 운영 반영 0.** 작업 지시: [frontend-stage1-order-20261129](../frontend-stage1-order-20261129/README.md). 배포 여부는 Codex 가 화면·변경·API 정합성을 검토한 뒤 정한다.

## 1. 후보와 범위

| 항목 | 값 |
|---|---|
| 기점 | `7afb5df5ef29e3ace6dcff57173422bacab25436` (frontend tree `ba34ee0f…`, 운영 frontend 와 같은 tree) |
| 후보 | **`eaec4494a08353cc56dff5a30fc220535761112f`** · 가지 `candidate/frontend-session-stage1-7afb5df5` · 작업 사본 `D:/tmp/fe-stage1-7afb5df5` (push 안 함) |
| 7afb 대비 | 12파일, +2,092/−1,473. 수정 3(`trading/[sessionId]/page.tsx`, `trading/dynamic/[id]/page.tsx`, `mocks/handlers.ts` +3줄), 추가 9(아래) |
| 불변 확인 | `git diff --quiet 7afb5df5` 통과: backend(web-api·core-engine·exchange-adapter·strategy-lib)·compose 2종·`.dockerignore`·PAPER 화면/`paperValuation.ts`/`paper-render.spec.ts`/`playwright.paper-render.config.ts`·`types.ts`·`api.ts`·hooks·`proxy.ts`·`app/api`(프록시·인증)·`package*.json`·`public`(MSW worker) |
| 커밋 안 함 | node_modules·.next·test-results·e2e/.auth·실비밀(작업 사본에 `.env*` 없음) |

추가 파일: `src/lib/sessionDetail/{format,query,model}.ts`(표시 규칙·엄격 조회 adapter·상태 어휘), `src/components/session-detail/{ui,SessionPriceChart,DecisionLog}.tsx`(공용 부품·기존 차트 이전·판단 기록), `src/mocks/sessionDetailScenarios.ts`(합성 시나리오), `playwright.session-detail.config.ts`, `e2e/session-detail.spec.ts`.

## 2. 무엇이 바뀌었나 (변경 전 → 후)

| 영역 | 이전 | 이후 |
|---|---|---|
| 구성 | 카드 8~12개를 세로로 반복, LIVE 는 어두운 테마 전용 색 | 상단(유형#ID·자금 모드·상태·전략·코인/감시·주기·시작·갱신) → 핵심 4칸 → `요약 / 포지션·주문(DYNAMIC: 포지션·이력) / 판단 기록 / 설정·위험` 탭. 밝은/어두운 모두 |
| 누락 값 | DYNAMIC `n()/fmt()/fmtPct()` 가 null→0, 조회 hook `?? []` 로 실패=빈 목록 | `num()` 판정 후 표시. 누락=`미확인`, NaN·무한대=`값 오류`(점선 밑줄·회색, 원값 title). 실패는 `조회 실패 — HTTP 500 · CODE` 로, 0·빈 목록으로 대신하지 않음 |
| 조회 상태 | 로딩/없음 2가지 | 불러오는 중 / 조회 실패 / 정상 응답의 0건 / 마지막 성공 뒤 갱신 실패(오래된 자료, 경과 시간) / 탭 닫힘(미조회) |
| 자금 모드 | DYNAMIC 은 값 없으면 REAL, LIVE 는 표시 없음 | LIVE `sessionType`·DYNAMIC `tradingMode` 그대로. 없으면 `자금 모드 미확인` |
| 보유 | LIVE `OPEN && size>0` 만, DYNAMIC 은 currentPosition | OPEN/CLOSING=현재 보유, CLOSED=이력(수량은 "과거 수량"), 그 외=상태 불명(어느 합계에도 넣지 않음) |
| 작은 값 | 0.004원 → "0" | `+0.004원`, `+<0.01%` |
| DYNAMIC 갱신 | `다음 갱신 N분 후`(세션 시계로 추정) | 목록 저장 시각만 표시 + "공유 유니버스 사용 시 실제 주기는 설정과 다를 수 있음" |
| WS | 표시 없음 | OPEN 보유 0 → "구독 0은 정상 유휴, 연결 장애 아님". 보유 조회 실패면 유휴 판단 안 함 |
| 운영 제어 | 헤더 버튼, DYNAMIC 정지는 확인 없음 | 점선 테두리 `운영 제어` 그룹으로 분리. 모든 버튼 확인창에 유형#ID·"정지에 시장가 청산 포함(기존 계약)". API·의미 변경 없음 |
| 조회량 | 화면 진입 시 6종 모두 주기 조회 | 세션·포지션만 상시. 주문/로그/차트/계좌는 해당 탭이 열렸을 때만 |

## 3. 필드별 원천·의미·시각·누락 처리

LIVE 원천: `GET /api/v1/trading/sessions/{id}`(LiveTradingSessionEntity 직렬화) · `/positions`(PositionEntity[]) · `/orders?page=0&size=50`(Page<OrderEntity>) · `/chart` · `GET /logs/strategy?sessionType=LIVE&sessionId` · 설정 탭에서만 `GET /account/summary`.
DYNAMIC 원천: `GET /api/v1/dynamic-sessions/{id}`(toMap + currentPosition + buildPnlBreakdown) · `/{id}/positions`(toHistoryMap[]) · `GET /logs/strategy?sessionType=DYNAMIC|DYN_PAPER&sessionId`.

| 화면 값 | 필드 | 의미(7afb backend 확인) | 시각 의미 | 누락/이상 처리 |
|---|---|---|---|---|
| 세션 장부 자산 | `totalAssetKrw` | 앱 내부 장부. DYNAMIC 은 매수 시 취득원가로만 갱신 — 보유 중 시세 미반영(controller 주석) | 응답 수신 시각만 | 미확인. 수익률은 initial·total 둘 다 숫자이고 initial>0 일 때만 화면 계산 |
| DYNAMIC 응답 `returnPct` | `returnPct` | 서버는 입력 누락 시 **0 반환** | — | 요약에 쓰지 않고 설정 탭에 원값만, 주석 표기 |
| 세션 가용 KRW | `availableKrw` | 세션 장부 주문 가능액. 계좌 전체 아님 | — | 미확인/값 오류 |
| LIVE 실현 손익 | `positions[].realizedPnl` 합(OPEN·CLOSING·CLOSED) | 매도 체결 시 `총액−매도수수료−수량×avgPrice`. **매수 수수료 포함 여부는 avgPrice 산정 경로마다 다름**(정산 정정 경로는 `funds/volume`) → 화면에서 추가 차감·가산 안 함 | — | 누락 건은 제외하고 "미확인 n건 제외". 전부 누락이면 미확인. 상태 불명 포지션은 제외 |
| DYNAMIC 실현/미실현/합 | `realizedPnl`·`unrealizedPnl`·`totalPnl` | 이 세션 포지션 집계. 실현은 **매수·매도 수수료 모두 뺀 순손익**(avgPrice=investedKrw/qty) | — | 미확인 |
| DYNAMIC 수수료·수수료 전 | `totalFee`·`grossPnl` | 이미 실현에 반영된 금액(참고) / "수수료 없었다면" 가정값 | — | 표시만, 차감 없음 |
| 현재 보유 | positions `status∈{OPEN,CLOSING}` | CLOSED 의 양수 size 는 과거 수량 | `openedAt`(포지션), `closingAt`(CLOSING 진입) | 조회 실패면 `조회 실패`(유휴·0건으로 바꾸지 않음) |
| 미실현(저장) | `unrealizedPnl` | DB 저장값. 평가 가격·시각 원천 없음 | 없음 | 미확인 |
| 주문 상태 | `state` | PENDING/SUBMITTED/PARTIAL_FILLED/UNKNOWN 및 모르는 값 = 미결 | `createdAt`=주문 행 생성, **`filledAt`=앱 체결 확인 시각**(거래소 체결 시각 아님) | 미결 n건 주의 표시 |
| 정산 | `fillAccountingPending`·`settlementFinal` | 정산 대기 / 확정 표시 | — | false·null 은 "확정 표시 없음"(미정산이라 단정하지 않음) |
| 주문 실패 | `failureCode` 우선, 없으면 `failedReason` 앞 120자 | 저장된 업무 필드 | — | HTTP 오류 원문은 어디에도 렌더링하지 않음 |
| 판단 기록 | `signal`·`wasExecuted`·`blockedReason`·`reason` | 신호 / 주문을 냈는가 / 차단 사유. 체결은 주문 탭 | `createdAt`=로그 기록 시각 | HOLD=관망, BUY/SELL+false+사유없음=“미실행—사유 기록 없음”, 로그 0건+RUNNING=“입력 준비 전일 수 있음, 신호 없음과 구분 불가”. 사후수익(return4h/24h) 미표시 |
| DYNAMIC 단계 | `scanState` | SCANNING / POSITION_MONITORING | — | 그 밖=단계 불명. SCANNING 인데 OPEN 보유 있으면 불일치 경고 |
| 감시 코인 | `watchlistJson` | 마지막 저장 목록 | `watchlistRefreshedAt`=세션 필드 저장 시각 | null=“미수신(0종목과 다름)”, 형식 오류=해석 안 함 |
| 청산 이력(DYNAMIC) | `exitPrice`·`returnPct`·`holdMinutes`·`exitReason`·`countsTowardPerformance`·`buy/sellReason`·`sellAt` | CLOSED+size0 = 미체결 정리(“해당 없음”), 성과 제외 배지 | `sellAt`=매도 주문 filled_at(앱 확인), 없으면 `closedAt` | 청산가 없음=“기록 없음” |
| 계좌 전체(LIVE 설정 탭) | `/account/summary` | 다른 세션 금액 포함 — 세션 값과 분리 표시 | `fetchedAt`=서버의 거래소 조회 시각 | API 키 없음 문구 |
| 차트 | `candles[].time/close`, `orders[].filledAt` | 기존 정의 유지(가장 가까운 캔들에 체결 표시) | 캔들 시각 / 앱 체결 확인 시각 | 종가 누락은 선을 끊음, filledAt 없는 주문은 “n건 미표시” |

## 4. 없는 원천 — 추가 API 요청표 (화면은 추정하지 않음)

| 필요 정보 | 현재 | 요청 |
|---|---|---|
| 세션별 실시간 구독·연결 상태 | `/settings/websocket/status` 는 전역(전 세션 합산) | 세션 OPEN 코인 대비 구독 여부·마지막 틱 시각 |
| DYNAMIC 후보 선택/제외 사유 | 없음(watchlistJson 만) | 갱신 회차별 후보·필터 탈락 사유·공유 유니버스 버킷 id |
| 실제 감시목록 갱신 주기 | 설정값 `watchlistRefreshMin` 만 | 공유 유니버스 사용 여부·실제 버킷 주기 |
| DYNAMIC 주문 목록 | 없음(이력 행의 주문 요약만) | `/dynamic-sessions/{id}/orders` 페이지 조회 |
| LIVE 실현손익의 매수 수수료 포함 정의 | avgPrice 경로마다 다름 | 응답에 순손익 정의/수수료 반영 플래그 |
| 미실현 평가 가격·시각 | 저장값만 | 평가 가격·평가 시각 |
| 자산 곡선·낙폭·누적 한도 사용량 | 없음 | 그리지 않음(FD02/03, 누적 한도 화면 노출은 별도 설계) |

## 5. 로컬 실행·검증

```bash
cd D:/tmp/fe-stage1-7afb5df5/crypto-trader-frontend
npm ci --prefer-offline        # lockfile 이 main 과 동일, 신규 의존성 0
SESSION_DETAIL_OUT=<사진 폴더> npx playwright test -c playwright.session-detail.config.ts
```

- 포트 3100 전용 `next dev`, `reuseExistingServer=false`, `NEXT_PUBLIC_USE_MOCK=true`, 테스트 전용 `AUTH_PASSWORD/SECRET`(e2e/auth-fixtures), `INTERNAL_BACKEND_URL=http://127.0.0.1:9`(도달 불가), `API_TOKEN=''`. 운영 `.env.local`·토큰 미사용, SSH·운영 API/DB 접속 0.
- 합성 시나리오(값은 시험 대역): LIVE 9201 CREATED · 9202 RUNNING/HOLD(OPEN+과거 CLOSED·0.004원·차단 로그) · 9203 CLOSING/부분 체결/UNKNOWN 주문/정산 대기 · 9204 STOPPED 정상 · 9205 누락 숫자·모드 누락·상태 불명·STOPPED 잔량 · 9206 success=false(원문에 SQL·가짜 토큰)/500/data null/형식 불일치 · 9207 404 · 9208 첫 성공 뒤 503 · 9209 RUNNING 거래0·로그0. DYNAMIC 9301 무보유 SCANNING · 9302 보유 감시+미체결 정리+성과 제외 · 9303 CLOSING · 9304 STOPPED · 9305 상태/단계/모드 불명·감시목록 형식 오류 · 9306 보유 이력 실패/로그 500 · 9307 오래된 자료 · 9308 PAPER CREATED/감시목록 미수신.

| 검사 | 결과 |
|---|---|
| TypeScript `tsc --noEmit` | 오류 0 |
| ESLint(변경·추가 파일 전부) | 문제 0 |
| `next build` 1회(최종 코드) | 성공 — 라우트 표에 `/trading/[sessionId]`·`/trading/dynamic/[id]` 포함 |
| 브라우저(Chromium, Playwright 1.62.1) | **21/21 통과** [원문](playwright-run.txt) |
| 요청 범위 | 21개 시험에서 `/api/proxy` 99건 전부 GET·전부 MSW(service worker) 응답, localhost:3100 밖 요청 0, POST/DELETE 0 [기록](screens/requests.jsonl) |
| 정지 확인창 취소 | 확인문에 "시장가 청산" 포함, 취소 시 쓰기 요청 0 |
| 원문 노출 | 9206·9306 화면 HTML 에 SQL 문구·가짜 토큰 없음 |
| 모바일 390px | 가로 넘침 없음(scrollWidth≤390), 표는 행 카드, 요약 2열·“값 정의 보기” 펼침 |
| 키보드 | 탭 좌우 화살표 이동을 시험으로 확인(→ 3회로 4탭 순회). Home/End·roving tabindex·초점 테두리는 코드 구현(시험 미포함). 읽기 순서: 목록 링크 → 제목·배지 → 상단 사실 → 운영 제어 → 요약 4칸 → 탭 → 탭 패널 |

실패·재실행 기록: 첫 전체 실행 19/21 — DYNAMIC 2건이 같은 글자(배지와 패널 제목 “스캔 단계”, “상태 불명: PAUSED”)를 동시에 찾는 **시험 선택자 엄격 모드 위반**이라 `.first()` 로 고친 뒤 해당 2건 재실행 통과. 이후 사진 확인에서 찾은 화면 결함 4건(상태 불명 포지션 실현값 합산, 전부 누락인 합계가 0원으로 보임, 좁은 열 단위 줄바꿈, 모바일 요약이 길어 탭이 늦게 보임)을 고치고 경계 2개를 시험에 추가, 전체 21/21 재실행. 기존 전체 e2e·PAPER 렌더 시험은 변경 파일과 무관해 반복하지 않았다(건너뜀). backend 회귀/PG/jar 없음.

## 6. 대표 화면

데스크톱(1280): [LIVE 요약 어두움](screens/live-9202-summary-desktop-dark.png) · [LIVE 요약 밝음](screens/live-9202-summary-desktop-light.png) · [LIVE 포지션·주문](screens/live-9202-positions-desktop-dark.png) · [LIVE 판단 기록](screens/live-9202-decisions-desktop-dark.png) · [LIVE 설정·위험](screens/live-9202-settings-desktop-dark.png) · [DYNAMIC 보유 감시](screens/dyn-9302-summary-desktop-dark.png) · [DYNAMIC 밝음](screens/dyn-9302-summary-desktop-light.png) · [DYNAMIC 무보유 유휴](screens/dyn-9301-scanning-desktop-dark.png) · [DYNAMIC 이력](screens/dyn-9302-positions-desktop-dark.png)
모바일(390): [LIVE 밝음](screens/live-9202-summary-mobile-light.png) · [LIVE 어두움(정의 펼침)](screens/live-9202-summary-mobile-dark.png) · [LIVE 행 카드](screens/live-9202-positions-mobile-light.png) · [DYNAMIC 밝음](screens/dyn-9302-summary-mobile-light.png) · [DYNAMIC 행 카드](screens/dyn-9302-positions-mobile-light.png)
상태: [미확인/불명](screens/live-9205-missing-unknown.png) · [조회 실패](screens/live-9206-errors.png) · [404](screens/live-9207-notfound.png) · [오래된 자료](screens/live-9208-stale.png) · [CLOSING·부분 체결](screens/live-9203-closing-partial.png) · [DYNAMIC 실패](screens/dyn-9306-errors.png) · 나머지는 [screens/](screens/)

## 7. 남은 한계와 다음 범위 제안

- 한계: 화면 시험은 MSW 합성 응답이다 — 실제 backend 응답 직렬화(BigDecimal 문자열/숫자, 엔티티 추가 필드)와의 대조는 운영 반영 검토 때 GET 전용으로 필요하다. `fillAccountingPending`·`settlementFinal` 의 정확한 운영 의미는 backend 담당 확인 전이라 "정산 대기/확정 표시"까지만 쓴다. 판단 기록은 최근 20건만 읽는다(페이지 이동 없음).
- 다음 범위 제안(1~2개): ① **세션 목록 2화면(LIVE·DYNAMIC)** 에 같은 부품·상태 규칙 적용(FE03 확장). ② §4 중 **세션별 구독 상태·DYNAMIC 주문 목록 읽기 API** 설계(FE04, backend 별도 승인).
