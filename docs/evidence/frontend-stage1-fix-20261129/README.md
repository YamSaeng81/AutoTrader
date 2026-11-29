# 프런트엔드 1차 보완 — F1~F3 (eaec4494 위)

**상태: 후보 제출, 운영 반영 0.** 지시: [총괄 검토 F1~F3](../review-frontend-eaec4494-20261129/README.md) · [야간 지시 §1](../overnight-20261129/CLAUDE_ORDER.md). 첫 제출 [frontend-stage1-20261129](../frontend-stage1-20261129/README.md)의 원문·체크섬은 바꾸지 않았다.

## 1. 후보

| 항목 | 값 |
|---|---|
| 기점 → 보완 | `eaec4494a08353cc56dff5a30fc220535761112f` → **`48539956`** (가지 `candidate/frontend-session-stage1-7afb5df5`, 사본 `D:/tmp/fe-stage1-7afb5df5`) |
| 변경 | frontend 7파일 +358/−71: 상세 2화면, `lib/sessionDetail/{model,query}.ts`, `components/session-detail/ui.tsx`, 합성 시나리오, e2e |
| 불변 | `git diff --quiet eaec4494 48539956` 통과: web-api·core-engine·exchange-adapter·strategy-lib·compose 2종·`package*.json` |

## 2. 고친 것

| 지적 | 이전 | 이후 |
|---|---|---|
| **F1** 손익 정의 | DYNAMIC "실현 손익(순) — 매수·매도 수수료 모두 뺀 순손익", 이력 "실현(순)", "수수료(반영됨)", "수수료 전 가정 손익(grossPnl)". LIVE "매도 수수료는 차감됨" | 양쪽 모두 **"저장 실현손익"**. 순손익 단정·`grossPnl` 표시 삭제. 서버 `totalFee`는 "수수료 환산(참고)" — 반영 여부 미확인, 화면 차감·가산 없음. 투입 KRW 힌트도 "수수료 포함 여부는 정산 경로마다 다름" |
| **F2** 현재 보유 0 | `state==='ok'`만 보고 "확정 0건", "구독 0은 정상 유휴이며 연결 장애가 아닙니다" | **보유 없음은 아래가 모두 참일 때만**: 세션·포지션 둘 다 신선한 정상 응답(`isFresh`: 갱신 실패·지연 아님) · 상태 불명 0건 · (DYNAMIC) `currentPosition`/`currentPositionId` 없음 · 운영 중이면 SCANNING. 아니면 값 `현재 미확인` + 사유(“마지막 확인 시 0건 / 현재 미확인(…갱신 실패)”, “상태 불명 n건 — 현재 보유 판단 불가”, “세션 응답에 현재 포지션이 있으나 이력에 없음”). 포인터 모순은 주의 문구도 추가. 구독 문구는 “무보유라면 구독 0이 정상일 수 있음. 실제 연결 상태는 미확인”, 미확정이면 “판단하지 않음” |
| **F3** CLOSED·수량 0 | `isOrphan`(CLOSED&&size0) → 청산가·실현·수익률 "해당 없음", 배지 "미체결 정리", LIVE 승패 집계에서 수량0 제외 | 수량 열은 **"기록 수량"**. `closedTradeKind`: ① `exitReason=ENTRY_REJECTED`·수량 0·`orderCount=0` → "무거래(예약 거절·주문 0)" 이때만 "해당 없음(무거래)" — backend `OrderRepository.CONFIRMED_NO_TRADE`와 같은 근거 ② 주문 수>0·청산가·실현값·체결 시각 중 하나라도 있으면 "청산됨 · 기록 수량 0", 값 그대로 ③ 그 외 "거래 여부 미확인 · 기록 수량 0". LIVE 응답엔 주문 수가 없어 ENTRY_REJECTED여도 ③. 서버 집계(유효 청산·승률)는 그대로, 힌트만 서버 정의(“기록 수량>0·실현값 있는 CLOSED”)로 정정. LIVE 화면 승패 문구는 무거래 확정·실현값 누락만 제외 |
| 요약 가독성 | 요약 칸 아래 DB 열 이름·긴 정의가 데스크톱에서 항상 보임 | 모든 화면 폭에서 접고 “값 정의 보기”로 펼침(원천 열 이름은 펼친 정의 끝 괄호). DYNAMIC 구독 기준 설명은 접힌 “구독 기준 보기”. 새 화면·API 없음 |
| 라벨 | DOGE 행 `ENTRY_REJECTED` 원문 노출(1회차 사진에서 발견) | 청산 사유 라벨 "예약 거절" 추가 |

## 3. 필드표 정정분 (첫 제출 §3·§4에 대한 차분 — 나머지 행은 유지)

| 화면 값 | 필드 | 정정된 의미 | 누락/이상 처리 |
|---|---|---|---|
| LIVE 저장 실현손익(합) | `positions[].realizedPnl` 합 | 저장 실현값의 단순 합. 수수료 반영 범위는 avgPrice 산정 경로마다 다름 — 순손익으로 단정 안 함 | 변경 없음(누락 제외·건수 표시) |
| DYNAMIC 저장 실현손익 | `realizedPnl` | 포지션 저장값 집계. REAL 매수 정산은 `avgPrice=funds/volume`, DYNAMIC 매도는 `순매도대금−수량×avgPrice` — PAPER 수수료 포함 평균가 경로와 다를 수 있어 **양쪽 수수료 반영을 보장하지 않음** | 미확인 |
| 수수료 환산(참고) | `totalFee` | 서버가 `investedKrw×요율`+`수량×청산가×요율`로 다시 계산한 값. 저장 실현 반영 여부 미확인 | 표시만, 차감 없음 |
| (삭제) | `grossPnl` | "수수료가 없었다면" 재구성 — 표시하지 않음 | — |
| 현재 보유 | positions/이력 OPEN·CLOSING + 세션 포인터 | 0건 확정은 §2 F2 조건 충족 시만 | 오래됨·불명·모순 → 현재 미확인 |
| 청산 이력 결과 | `status`·`size`·`exitReason`·`orderCount`·`exitPrice`·`realizedPnl`·`buyAt/sellAt` | §2 F3 분류. 수량은 기록 수량 | 무거래 확정만 "해당 없음" |
| DYNAMIC 유효 청산 | `closedTradeCount` | 서버 정의: 기록 수량>0이고 실현값 있는 CLOSED | 변경 없음 |

**추가 API 요청(첫 제출 §4에 추가):** ① 포지션별 원천 총원가(매수 체결대금+매수 수수료)·매도 순대금과 **정산 확정 플래그** — 저장 실현이 순손익인지 화면이 판정할 근거 ② LIVE 포지션 응답의 주문 수(또는 무거래 확정 플래그) — 현재는 LIVE ENTRY_REJECTED도 무거래 확정 불가 ③ 세션별 구독·연결 상태(기존 요청 유지 — 이번 변경으로 "연결 장애 아님" 문구는 제거됨).

## 4. 검증

| 검사 | 결과 |
|---|---|
| `tsc --noEmit` | 오류 0 |
| ESLint(변경 7파일) | 문제 0 |
| 브라우저 1회차(전체 30) | **29/30** — [원문](playwright-run1.txt). 실패 1건: 기존 `RUNNING/HOLD` 시험이 `'과거 수량'` 문구를 찾음. 원인: 이번 F3에서 열 제목을 '기록 수량'으로 바꿨는데 시험 기대 문구 갱신 누락(시험기 오류, 제품 판정 아님) |
| 2회차(해당 1건) | 기대 문구를 '기록 수량'으로 고쳐 1/1 통과 [원문](playwright-run2.txt) |
| 3회차(F3 DYNAMIC 1건) | 1회차 사진에서 발견한 `ENTRY_REJECTED` 원문 라벨을 "예약 거절"로 고친 뒤 1/1 [원문](playwright-run3.txt) |
| `next build` 1회(최종 코드) | 성공 — `/trading/[sessionId]`·`/trading/dynamic/[id]` 포함 [원문](build.txt) |
| 요청 범위 | 3회 합계 `/api/proxy` 145건 전부 GET·전부 MSW 응답(200 130·500 8·503 5·404 2), 외부 요청 0, POST/DELETE 0 ([1](screens/requests.jsonl)·[2](screens-run2/requests.jsonl)·[3](screens-run3/requests.jsonl)) |
| 건너뜀 | backend 회귀·PG·jar·기존 전체 e2e·PAPER 렌더 — 변경 범위 밖이라 반복하지 않음 |

기존 시험 중 제품 변경으로 기대값을 **바꾼** 것(낮춘 것 아님): 9301 “연결 장애가 아닙니다” → “보유 없음 + 현재 0건 확정 + 연결 상태 미확인” 및 해당 문구 부재 확인 / 9302 “미체결 정리” → “청산됨 · 기록 수량 0”(FORCED_STOP·수량0·주문2) 및 “미체결 정리” 부재 / 모바일 정의 문구 / 9307에 “현재 미확인(세션 갱신 실패)” 추가.

직접 경계(신규 9건): F1 LIVE 9210·DYNAMIC 9312(매수 7,500·수수료 3.75·순매도 7,501·저장 +1 → “+1원” 저장값 표시, `−2.75`·`grossPnl 8.5`·“순”/“수수료 전 가정”/“반영됨” 문구 부재) / F2① LIVE 9212·DYNAMIC 9309(첫 정상 빈 목록은 “보유 없음”, 갱신 500 뒤 “보유 없음” 0건·“마지막 확인 시 0건”) / F2② 9213·9310(상태 불명만) / F2③ 9311(currentPosition 있음·이력 빈 목록) / ④ 기존 9301(신선한 정상 빈 목록은 확정 유지) / F3 DYNAMIC 9313(주문2·실현12.5·청산가905는 보임, 원천 누락은 “거래 여부 미확인”, ENTRY_REJECTED·주문0만 “해당 없음(무거래)” 3칸) / F3 LIVE 9211(수량0 실현 +3 보임, 원천 누락·ENTRY_REJECTED 둘 다 미확인).

## 5. 대표 화면

데스크톱: [F1 LIVE 정의 펼침](screens/fix-live-9210-f1-notes-open.png) · [F1 LIVE 이력](screens/fix-live-9210-f1.png) · [F1 DYNAMIC](screens/fix-dyn-9312-f1-desktop.png) · [F2① LIVE](screens/fix-live-9212-f2-stale-empty.png) · [F2① DYNAMIC](screens/fix-dyn-9309-f2-stale-empty-desktop.png) · [F2③](screens/fix-dyn-9311-f2-pointer.png) · [F3 DYNAMIC](screens-run3/fix-dyn-9313-f3-desktop.png) · [F3 LIVE](screens/fix-live-9211-f3.png)
모바일 390: [F1 DYNAMIC](screens/fix-dyn-9312-f1-mobile.png) · [F2① DYNAMIC](screens/fix-dyn-9309-f2-stale-empty-mobile.png) · [F3 DYNAMIC 행 카드](screens-run3/fix-dyn-9313-f3-mobile.png)
1회차의 수정 무관 사진과 라벨 수정 전 F3 사진은 대표가 아니라 보존하지 않았다(실행 원문 로그는 보존).

## 6. 남은 한계

- 합성 응답 시험이다. 실제 체결 행·오류·캐시 갱신 실패의 운영 직렬화 호환은 총괄 GET 대조가 필요하다.
- 세션 응답 자체가 갱신 실패 중이면 DYNAMIC 상세는 상단 갱신 상태만 경고하고, 0건 확정은 막는다(값은 마지막 성공 자료).
- 사용률은 이 환경에서 직접 관측되지 않았다(미확인, 0%로 보지 않음).
