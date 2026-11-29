# 프런트엔드 목록 정리 — LIVE·DYNAMIC 세션 목록 (FE03 확장)

**상태: 후보 제출, 운영 반영 0.** 지시: [야간 지시 §2](../overnight-20261129/CLAUDE_ORDER.md). 기점은 F1~F3 보완 [`48539956`](../frontend-stage1-fix-20261129/README.md).

## 1. 후보

| 항목 | 값 |
|---|---|
| 기점 → 후보 | `48539956` → **`913f5ebf`** (가지 `candidate/frontend-session-stage1-7afb5df5`, 사본 `D:/tmp/fe-stage1-7afb5df5`, 원격 보존) |
| 변경 | frontend 10파일 +714/−525: 목록 2화면, 공용 `components/session-list/SessionListView.tsx`(신규), `lib/sessionDetail/model.ts`(상세에 있던 단계·감시목록 해석 이전 + 상태 묶음), 합성 목록 시나리오(신규)·핸들러 등록, 시험 설정 대상 패턴, 목록 시험(신규) |
| 불변 | `git diff --quiet 48539956 913f5ebf` 통과: backend 4모듈·compose 2종·`package*.json`·`lib/api.ts`·`lib/types.ts`·`hooks/`·`app/paper-trading` |
| 범위 밖 | PAPER 화면·522~587 자료 열람/변경 없음. 세션 생성 폼·전체 비상 정지 창은 그대로 |

## 2. 무엇이 바뀌었나

| 영역 | 이전 | 이후 |
|---|---|---|
| 행 구성 | 카드마다 배치가 다름. 상태 점 색, LIVE 는 모드 표시 없음, DYNAMIC 은 모드 없으면 REAL 취급(`?? 'REAL'`) | 두 목록 같은 열: **세션(유형#ID → 상세 링크) · 상태(자금 모드·세션 상태·DYNAMIC 단계) · 전략·주기 · 코인(LIVE 고정)/감시(DYNAMIC 동적·저장 목록 수·현재 필드) · 세션 가용 · 장부 자산(+장부 기준 %) · 시작/정지 · 제어**. 모드 누락은 "자금 모드 미확인" |
| 숫자 | `Number(x ?? 0)`·`toLocaleString()` — 누락=0, DYNAMIC 수익률은 서버 `returnPct`(누락 시 0) | 상세와 같은 `Val`: 누락=미확인, NaN=값 오류. 장부 기준 %는 initial·total 둘 다 있을 때만 행 단위 계산(“장부 기준”), 서버 `returnPct` 미사용 |
| 조회 상태 | hook `select` 가 실패·`data:null` 을 `[]` 로 → “등록된 세션이 없습니다” | 엄격 조회: 실패=“세션 목록 조회 실패 — HTTP/코드”(원문 미노출), 정상 0개=“정상 응답 — 등록된 세션 0개”, 마지막 성공 뒤 실패=오래된 자료 경고 + 마지막 행 유지 + 상단 갱신 상태 |
| 필터·검색 | LIVE “운영 중만” 체크, DYNAMIC 운영 중/전체 2단 | 상태 필터 6개(운영 중·운영·대기·대기·정지·**상태 불명**·전체, 각 건수), ID(`#215`·숫자 앞부분)/전략·코인 검색, 정렬(최신 ID·오래된 ID·상태순). 기본은 기존과 같게 LIVE=운영 중, DYNAMIC=운영·대기. sessionStorage 에 저장해 상세 링크·뒤로가기로 돌아와도 유지 |
| 요약 | LIVE: 서버 상태 `?? 0`(실패=0), “총 손익”, WS “Connected”. DYNAMIC: 목록 세션 수·“포지션 보유”(=POSITION_MONITORING 수) | LIVE: 서버 값만 — 운영 세션 n/전체, 거래소 상태(전역)·전역 WS, OPEN 포지션(LIVE 전체·CLOSING 제외), **LIVE 전체 저장 손익(서버)**(저장 실현+미실현 합, 순손익 단정 안 함). DYNAMIC: 응답 세션 수·운영 중·**보유 감시 단계**(세션 필드일 뿐 보유 확정 아님)·자금 모드 미확인 수. 금액 합계는 화면에서 만들지 않음. 정의·원천 열 이름은 “값 정의 보기” 안 |
| 제어 | 목록 정지·시작은 확인 없음(DYNAMIC 비상정지만 확인) | 시작/재시작/정지/비상정지/삭제 모두 대상 `유형 #ID (모드·코인)` 을 적은 확인창. 정지 확인문에 시장가 청산 포함, REAL·모드 미확인 시작은 실자금 경고. 상태 불명 행은 제어 없음. API·의미 변경 없음 |
| 테마·모바일 | 어두운 테마 전용 색(`text-white`) | 밝은/어두운 모두. 390px 은 기존 `DataTable` 행 카드(가로 넘침 없음) |

## 3. 원천과 추정하지 않는 것

- LIVE 행: `GET /trading/sessions`(엔티티 직렬화). 요약: `GET /trading/status`(`LiveTradingService.getGlobalStatus` — totalPnl=LIVE 포지션 저장 손익 합), `GET /trading/health/exchange`(전역).
- DYNAMIC 행: `GET /dynamic-sessions`(`toMap` — 손익 분해 없음). 그래서 DYNAMIC 목록엔 손익 열이 없다(상세에서 확인).
- 추정하지 않음: 거래 0·정산 완료·낙폭·평가 자산·세션별 실시간 연결 정상 여부·필터 결과 합계. 필요한 원천은 [읽기 API 계약](../read-api-contracts-20261130/README.md)에 정리.

## 4. 검증

| 검사 | 결과 |
|---|---|
| `tsc --noEmit` · ESLint(변경 파일) | 오류 0 · 문제 0 |
| 목록 1회차(12) | **11/12** [원문](playwright-run1.txt). 실패 1: `getByRole('button', { name: '정지' })` 가 '비상정지'도 잡는 **시험 선택자 엄격 모드 위반**(제품 판정 아님) |
| 2회차(해당 1건) | `exact: true` 로 고쳐 1/1 [원문](playwright-run2.txt) |
| 최종 전체(상세 30 + 목록 12) | **42/42** [원문](playwright-final.txt) — 상세 화면에서 판정 함수를 옮겼으므로 상세 묶음도 함께 1회 |
| `next build` 1회 | 성공 — `/trading`·`/trading/dynamic`·두 상세 경로 포함 [원문](build.txt) |
| 요청 범위 | 3회 합계 `/api/proxy` 308건 전부 GET·MSW 응답(200 277·503 17·500 12·404 2), 외부 0, POST/DELETE 0 ([1](screens-run1/requests.jsonl)·[2](screens-run2/requests.jsonl)·[최종](screens-final/requests.jsonl)). 확인창 취소 2회(LIVE 정지·DYNAMIC PAPER 시작) 뒤에도 쓰기 0 |
| 건너뜀 | backend 회귀·PG·jar·기존 전체 e2e·PAPER 렌더 |

목록 시험 사례: LIVE 정상(기본 운영 중 2행·전체 5·검색 `rsi`/`#920`·정렬·정지 확인창 취소·상세 링크 복귀와 뒤로가기 모두 필터/검색/정렬 유지) / 밝은·390 / 빈 목록 / 누락·불명(모드 미확인을 REAL 로 안 바꿈·NaN=값 오류·HALTED 는 정지가 아닌 불명 필터·제어 없음·서버 totalPnl 누락=미확인) / success=false(원문·“0개” 미표시) / 첫 성공 뒤 503. DYNAMIC 정상(기본 운영·대기 3행·보유 감시 단계·현재 필드·PAPER·목록 미수신·PAPER 시작 확인창 취소·검색 후 상세 왕복 유지) / 390·밝은 / 누락·불명(PAUSED·단계 불명·형식 오류·가용 누락) / 실패 / 빈 목록 / 오래된 자료.

## 5. 대표 화면

[LIVE 어두움](screens-final/list-live-normal-desktop-dark.png) · [LIVE 밝음](screens-final/list-live-normal-desktop-light.png) · [LIVE 390](screens-final/list-live-normal-mobile-light.png) · [LIVE 누락·불명](screens-final/list-live-missing-unknown.png) · [LIVE 실패](screens-final/list-live-error.png) · [LIVE 오래된 자료](screens-final/list-live-stale.png)
[DYNAMIC 어두움](screens-final/list-dyn-normal-desktop-dark.png) · [DYNAMIC 밝음](screens-final/list-dyn-normal-desktop-light.png) · [DYNAMIC 390](screens-final/list-dyn-normal-mobile-light.png) · [DYNAMIC 누락·불명](screens-final/list-dyn-missing-unknown.png) · [DYNAMIC 실패](screens-final/list-dyn-error.png) · [DYNAMIC 오래된 자료](screens-final/list-dyn-stale.png)
1·2회차 사진과 최종 회차의 상세 화면 사진은 대표가 아니라 보존하지 않았다(요청 기록·실행 원문은 보존).

## 6. 남은 한계

- 합성 응답 시험. 운영 목록 직렬화(엔티티 추가 필드·BigDecimal 문자열)와의 대조는 총괄 GET 확인이 필요하다.
- 필터 상태는 같은 탭의 sessionStorage 에만 남는다(주소 공유로 전달되지 않음).
- LIVE 세션 생성 폼·전체 비상 정지 창은 기존 어두운 스타일 그대로다(제어 확장 금지로 손대지 않음).
