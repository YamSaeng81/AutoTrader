# 프런트엔드 읽기 API 통합 — 주문 허용 필드·DYNAMIC 주문 탭·시험 누적 한도 (12af16c0 위)

**상태: 후보 제출, 운영 반영 0.** 지시: [11-30 검토 §Claude 다음 작업](../review-read-api-12af16c0-20261130/README.md). backend 전체 회귀·PG·jar는 Codex 진행분이라 실행하지 않았다.

## 1. 후보

| 항목 | 값 |
|---|---|
| 기점 → 후보 | `12af16c0` → FE03 3커밋 원문 이식(`1b497d5d`·`e88d89c9`·`b9a4fd68`) → **`44ab73de`** (가지 `candidate/fe-readapi-12af16c0`, 사본 `D:/tmp/fe-readapi-12af16c0`, 원격 보존) |
| 이식 확인 | patch-id 3/3 일치: eaec4494=`4fc75766…`, 48539956=`ee80ae15…`, 913f5ebf=`e8b819b5…`. 이식 직후 frontend는 `913f5ebf`와 차이 0 |
| 불변 | `git diff --quiet 12af16c0 44ab73de -- . ':!crypto-trader-frontend'` 통과(backend 4모듈·compose·스크립트). frontend 안에서도 `package*.json`·`hooks/`·`app/paper-trading` 차이 0 |
| 변경 | frontend 11파일 +891/−61: 상세 2화면, `lib/api.ts`(GET 2개·주문 sort 인자), `lib/types.ts`(DTO 3종), `lib/sessionDetail/query.ts`(실패 종류 `scope`), 신규 `lib/sessionDetail/orders.ts`·`components/session-detail/SessionOrders.tsx`·`TrialCostCapPanel.tsx`, 합성 시나리오, 신규 시험 `e2e/session-readapi.spec.ts`, 시험 설정 대상 패턴 |
| 범위 밖 | 자산 곡선·monitoring/PnL API·전역 raw 로그 UI(`settings/upbit-logs`) 제거는 추가하지 않음. 전역 `/trading/orders` 타입(`LiveOrder`)은 그대로 |

## 2. 프런트 소비 계약

| GET | 언제 읽나 | 화면이 검사하는 것 | 실패·경계 표시 |
|---|---|---|---|
| `/trading/sessions/{id}/orders?page&size=20&sort` | 요약(첫 쪽·`createdAt,desc`), 포지션·주문 탭(선택 쪽·정렬) | 모든 행 `sessionKind=LIVE`·`sessionId=id`, `number=요청 쪽` | 어긋나면 `응답 범위… · ROW_SESSION_MISMATCH/PAGE_MISMATCH` 실패(행 미표시) |
| `/dynamic-sessions/{id}/orders?page&size=20&sort` | 포지션·이력 탭에서만 | 봉투 `sessionKind`(REAL→DYNAMIC, PAPER→DYN_PAPER)·`sessionId`·`tradingMode`·`page.number`·`sort` + 모든 행 범위 | 모드 미확인이면 **요청 안 함**. `success=false`·불일치·503은 실패/오래된 자료로, 빈 목록과 구분 |
| `/trading/trial-cost-cap` | 설정·위험 탭에서만(30초 갱신) | `enabled` 불리언 | 503 `TRIAL_COST_CAP_READ_FAILED`는 값 없이 실패 표시 |

- 조회 키에 세션·종류·쪽·크기·정렬을 모두 넣어 이전 세션·이전 쪽 자료를 현재 값으로 쓰지 않는다(새 응답 전엔 "불러오는 중").
- 주문 표(LIVE·DYNAMIC 공용): 실패 코드 → `실패 코드 X`, 코드 없이 `hasFailedReason=true` → **`실패 원문 비공개`**. `hasExchangeOrderId` → `제출 식별값 있음` + `exchangeOrderIdTail`(없으면 꼬리 미표시). 정산: `fillAccountingPending` → 정산 대기, `settlementFinal=true` → 정산 확정, **`false` → 확정 표시 없음**(미정산 확정 아님), NULL → 정산 표시 미확인. reported·applied 차이 → `정산 확정 · 정정 기록`/`보고·반영 차이`, `feeSource=ESTIMATED`·`fillPriceSource` 보조 표시. `PARTIAL_FILLED`·취소/실패 전 일부 체결·FILLED인데 수량 없음·`UNKNOWN`(+`unknownReason`)·NULL 상태를 따로 표시. 패널 머리에 "행 ≠ 체결". `filledAt`은 기존대로 "앱 체결 확인".
- 누적 한도 패널: "전체 시험 값 · 계좌 잔고·월 손실 한도 아님". 보수적 사용액·확정 원가 합에 **선행 원가 포함** 표기, 남은 보수적 한도는 매도대금 복원 없음. 이 세션 판정은 backend `check` 순서(설정 무효 → 비회원 ALLOW 통과/REJECT 거절 → 회원 무효 → 행 판정 불가 → 금액)를 따른다: 비회원+`REJECT` → **"비회원 · 새 실자금 매수 차단"**, `blockingProblem`이 있으면 사용액이 있어도 정상으로 표시하지 않음, `null`도 "다음 매수 통과 보장 아님". 비활성/설정 무효/PAPER(대상 아님)/자금 모드 미확인/초과/미확정 행 수/`lastDecision` 미수집(NOT_COLLECTED)을 구분. 회원·금액은 응답에서만 읽음(시험은 서로 다른 시험 ID·한도 두 벌로 확인).

## 3. 검증

| 검사 | 결과 |
|---|---|
| `tsc --noEmit` · ESLint(변경 11파일) | 오류 0 · 오류 0/경고 1(`api.ts:28 _page`, 기존 코드) [tsc](tsc.txt) [lint](eslint.txt) |
| 1회차 새 시험(13) | **11/13** [원문](playwright-run1.txt). 실패 2: 시험의 기대 URL을 `sort=createdAt%2Cdesc`로 적었으나 axios는 쉼표를 그대로 보냄(`sort=createdAt,desc`) — **시험 기대값 오류**, 화면·요청은 정상 |
| 2회차(해당 2건) | 기대 URL 수정 후 2/2 [원문](playwright-run2.txt) |
| 최종 전체(상세 30 + 목록 12 + 통합 13) | **55/55** [원문](playwright-final.txt) |
| `next build` 1회 | 성공 — `/trading/[sessionId]`·`/trading/dynamic/[id]` 포함 [원문](build.txt) |
| 요청 범위 | 3회 합계 `/api/proxy` 501건 전부 GET·MSW 응답(최종 369: 200 338·503 15·500 14·404 2), 외부 0, POST/DELETE 0, 전역 `/trading/orders` 우회 0 ([1](requests/run1.jsonl)·[2](requests/run2.jsonl)·[최종](requests/final.jsonl)). 오류 원문 표식 미노출 |
| 격리 | 독립 포트 3100(`reuseExistingServer=false`), `NEXT_PUBLIC_USE_MOCK=true`, 프록시 대상 `127.0.0.1:9`(도달 불가), `API_TOKEN` 빈 값, 시험 전용 인증 |
| 건너뜀 | backend 회귀·PG·jar(Codex), 기존 전체 e2e·PAPER 렌더 |

통합 시험 사례: LIVE 계약 9행 표시·쪽 넘김·정렬 초기화 / 390 밝은 카드(가로 넘침 0) / LIVE 행 범위 불일치. DYNAMIC REAL 범위·계약·**늦게 오는 2쪽 동안 1쪽 행 미표시**·정렬 / 9302→9301 화면 내 전환 중 이전 세션 주문 미표시 / PAPER `DYN_PAPER` 정상 0건 / 모드 미확인 요청 0 / `success=false` / 봉투 종류 불일치 / 첫 성공 뒤 503 오래된 자료. 한도 LIVE 회원 정상(설정 탭 전 요청 0) / 비활성·설정 무효·503·비회원 ALLOW·모드 미확인 / DYNAMIC 비회원 REJECT·회원 무효(사용액 있어도 차단)·행 판정 불가·초과(다른 한도값)·PAPER·회원 정상.

## 4. 대표 화면

주문: [LIVE 어두움](screens-final/live-9214-orders-desktop-dark.png) · [LIVE 390 밝음](screens-final/live-9214-orders-mobile-light.png) · [DYNAMIC 어두움](screens-final/dyn-9302-orders-desktop-dark.png) · [DYNAMIC 실패](screens-final/dyn-9306-orders-error.png) · [DYNAMIC 오래된 자료](screens-final/dyn-9315-orders-stale.png)
한도: [LIVE 회원](screens-final/cap-live-9202-member.png) · [설정 무효](screens-final/cap-live-9203.png) · [503](screens-final/cap-live-9206.png) · [비회원 REJECT](screens-final/cap-dyn-9301.png) · [회원 무효](screens-final/cap-dyn-9304.png) · [초과](screens-final/cap-dyn-9312.png)
1·2회차 사진과 최종 회차의 기존 상세·목록 사진은 보존하지 않았다(실행 원문·요청 기록은 보존). 이번 세션 도구 제약으로 Claude가 사진을 직접 열어 보지는 못했고, 화면 내용은 시험의 문구·속성 단언으로 확인했다.

## 5. 남은 한계

- 합성 응답 시험이다. 실제 GET 계약 대조(BigDecimal 직렬화 숫자/문자열, PageImpl 키, 실제 회원·금액)는 운영 반영 전 총괄 확인이 필요하다. 화면은 숫자/문자열 모두 `num()`으로 해석한다.
- 한도 시나리오 선택은 MSW에서 요청 referrer의 세션 번호로 했다(시험 장치일 뿐 제품 동작 아님).
- LIVE 요약의 미결 주문 경고는 최근 20건 기준이다(전체 미결 건수 아님 — 문구에 명시).
- `settings/upbit-logs`는 여전히 전역 `/trading/orders` 엔티티 원문을 쓴다(이번 범위 밖, 지시대로 제거하지 않음).
