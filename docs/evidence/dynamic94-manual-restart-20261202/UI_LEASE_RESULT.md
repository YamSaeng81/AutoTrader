# 화면 감시 임대 상태 표시 — 독립 프런트 후보 제출

12-02 Claude 로컬 개발 제출. **서버 반영, push, 운영 읽기는 하지 않았다.** 후보 가지는 `candidate/ui-supervision-lease-48f44109`, 커밋은 **`d73ea7e125df17596eb33667eddcc2f8d21df742`**(부모 48f44109, 프런트 9파일 +456/−3)이다. 차분은 [patch](ui-lease/ui-lease-48f44109..d73ea7e1.patch)이고 체크섬은 [SHA256SUMS-ui-lease](SHA256SUMS-ui-lease)이다.

## 무엇이 보이나

LIVE/DYNAMIC 상세 머리글 바로 아래에 '감시 임대' 상태 줄이 생긴다. 기존 GET `/api/v1/trading/supervision-lease`만 10초마다 읽고, 원천 값은 접힌 상세로 보여 준다. 시작·정지·비상정지 버튼과 API는 그대로이고, 임대 부여 POST나 자동 시작은 없다.

| 상태 | 표시 |
|---|---|
| 회원·무임대(부여 기록 없음) | `실행 중 · 임대 없음/만료 — 신규 매수 차단` + "현재 기동에서 부여 기록 없음 — 감시기가 연결되지 않았거나 최초 부여 전". 매도·보호 청산·정지는 임대와 무관하다고 함께 적는다 |
| 회원·만료/갱신 실패 | 같은 차단 표시 + 부여 기록 n회 + 최근 연속 실패 n회·코드 |
| 회원·유효 | `마지막 확인 시 임대 유효` + "매수 신호·누적 한도·기타 승인을 보장하지 않음". 실패 기록이 있으면 경고 색 |
| 유효였으나 조회 시점 남은 시간이 지남 | `마지막 확인 시 임대 유효 — 현재 미확인`. 남은 시간은 서버 조회 시점 값으로만 보이고, 화면 시계로 줄이거나 늘리지 않는다 |
| 설정 부분/무효 | `감시 임대 설정 무효 — 모든 REAL 신규 매수 차단`(회원 판정 전, LIVE 비회원도 해당) |
| 비회원(#203 형) | `감시 임대 대상 아님(비회원)` |
| PAPER | `PAPER — 실자금 감시 임대 대상 아님`(설정이 무효여도 같다) |
| 비활성(빈 설정) | `감시 임대 관문 비활성(기존 동작)` |
| 503, 구판 404, 형식 오류, 통신 실패 | `감시 임대 조회 실패 — 현재 미확인`. 404는 '이전 배포일 수 있으나 추정하지 않음'으로 표시하고, 0·비활성·허용으로 바꾸지 않는다 |
| 첫 조회 뒤 갱신 실패 | `감시 임대 오래된 자료 — 현재 미확인` + 마지막 성공 값은 '현재 값 아님'으로 표시 |
| 자금 모드 불명 | `임대 판정 보류 — REAL/PAPER 구분 불명` |

형식 검사는 엄격하다. valid가 boolean이 아니거나, 숫자가 음수·소수이거나, 비활성인데 유효로 오거나, 무효 사유가 빠지면 형식 실패로 처리한다.

## 시험(모의 GET만, Next dev + Chromium + MSW)

- [session-lease.spec](ui-lease/runs/run7-lease-final.log) **15/15**. 대상 94형 무임대·유효·만료, 남은 시간 경과, 갱신 실패로 인한 오래된 자료, 설정 무효, 503·구판 404·형식 오류, 비활성, PAPER, LIVE 비회원, LIVE 비회원+설정 무효, 모드 불명, 모바일 390에서 넘침 0을 확인했다. 모든 경우에 /api/proxy 쓰기 0·`/renew` 0·외부 요청 0·MSW 응답·오류 원문 미노출을 단언한다([요청 기록](ui-lease/screens/requests.jsonl), 캡처 5장 [screens/](ui-lease/screens/)).
- 직접 영향 묶음(상세·읽기API·과거 참조·임대) [67/67](ui-lease/runs/run6-direct-specs.log). [tsc 0](ui-lease/runs/tsc.log), [lint 오류 0](ui-lease/runs/lint.log)(경고 1은 기존 api.ts:28).
- backend 전체 회귀·jar·FE build는 반복하지 않았다.

**실패 원문 보존**
- [run1](ui-lease/runs/run1-webserver-FAILED.log): node_modules 연결(junction)을 Turbopack이 거부했다. 로컬 복사로 바꿔 해결했다(네트워크 설치 없음).
- [run2](ui-lease/runs/run2-3selector-FAILED.log): 시험 선택자 결함 3건(같은 문구가 알림과 상세에 모두 있음, 값과 설명이 한 요소에 있음).
- [run4](ui-lease/runs/run4-session-config-all.log): 3건 실패.
  - ① 내 '자금 모드 미확인' 문구가 기존 시험의 부분 문자열 찾기와 충돌했다. 제품 문구를 'REAL/PAPER 구분 불명'으로 바꿨다.
  - ②③ 모의투자 이력 1280px 표가 넘친다(869>849/861). **변경 전 48f44109에서도 3회 중 1회 같은 수치로 실패**했다([기점](ui-lease/runs/base-48f44109-paperhistory-1280-rep3.log)/[후보](ui-lease/runs/cand-paperhistory-1280-rep3.log)). 기존 간헐 결함이며 이번 변경과 무관해 고치지 않았다.

## 통합 제안(운영 의존성)

- 이 프런트 후보는 adopt-r1([ADOPT_RESULT](ADOPT_RESULT.md))과 독립이다. 서버에 따로 올리지 않았다.
- 함께 배포하면 Git 소스 핀(48f44109→통합 SHA)·frontend 이미지·StartedAt이 바뀐다. adopt의 감시 원문 `PRODUCT` 상수와 manifest는 48f44109 기준이므로, **통합 SHA로 배포하려면 감시 PRODUCT·manifest·새 핀을 그 SHA로 다시 고정해야 한다.** 그 뒤 설정 핀 변경, backend 재기동, 새 boot 인수, 등록 작성은 한 번에 한다.
- frontend만 재생성하면 backend boot는 바뀌지 않는다. 다만 frontend StartedAt이 바뀌므로 감시 핀 인수값(frontend_started_at)도 새로 받아야 한다.
