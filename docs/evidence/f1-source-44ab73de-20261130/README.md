# 12-01 고정1 F1 보충 출처 초안 — 운영 소스 44ab73de (Claude 제출, 운영0)

2026-11-30 KST. [작업 지시](../dec-readiness-20261130/CLAUDE_TASK.md) §0. **실행 승인이 아니다.** 서버 호출·텔레그램·POST·cron·예약 0. 실제 당일 실행 판정은 Codex가 당일 근거로 한다.

## 왜 필요한가

RUNBOOK의 F 변수는 `NEW=0e1d2a02`, F1 이미지 핀은 V172D4 `2c5d8427`이다. v1.255 사본([postdeploy-next-20261128](../postdeploy-next-20261128/README.md))은 `1b719645`/`66c4eba8`이다. 지금 운영 소스 `44ab73de`(backend 제품 `12af16c0`)에서는 둘 다 HEAD·이미지 핀 불일치로 멈춘다. 운영 소스 `44ab73de`에는 `docs/LIMITED_LIVE_TEST_RUNBOOK.md` 자체가 없다(이 초안은 main `b78ccadd`의 RUNBOOK에서 블록을 꺼낸다). F2-1·F5-3v처럼 RUNBOOK/OPS를 `git show SHA:`로 꺼내는 단계는 main 쪽 검토 SHA를 써야 한다.

## 파일

| 파일 | 내용 |
|---|---|
| `make_f1_44ab.py` | `b78ccadd` RUNBOOK(blob `aa0ddef0`)에서 F 변수/F1/F2를 꺼낸다. 세 블록이 `d76d9ab2`(v1.255 출처)와 바이트 동일함을 확인한다. 정확한 치환 수로만 바꾸고 옛 핀(0e1d2a02·2c5d8427·maint-v172·V172D4)이 남으면 멈춘다 |
| `F-variables-44ab.sh` / `F1-44ab.sh` | 새 초안. bash -n 통과 |
| `F-pins-44ab.diff` | 원문 대비 차이 전부 |
| `pins-44ab.json` | 고정값·원문 해시·F2 불변 해시·`final_S: not_confirmed`·`F1_executed: false` |
| `stubs.sh` / `test_f1_44ab.py` | 함수 대역 경계 시험. 사례마다 새 임시 HOME. ssh/scp는 대역에서 항상 실패(97)하고 호출 로그를 남긴다 |
| `test-r1`~`test-r4` | 실행 회차. 실패 회차 보존 |

## 치환표

| 위치 | 원문(RUNBOOK) | 초안 |
|---|---|---|
| F 변수 `M` | `~/start-sid203` | `~/start-sid203-44ab`(옛 통과 표지·실패 표지·start-sent 재사용 안 함) |
| F 변수 `NEW` | `0e1d2a02…` | `44ab73de7b6458dfcb7a0e50816f31e020286074` |
| F1 HEAD 문구 | 0e1d2a02 | 44ab73de |
| F1 backend 이미지 | `2c5d8427…` + `~/maint-v172/image-new.txt` | `7b936521a30cb23e…8351d` + 배포 기록 `~/work-batches/readapi-deploy-20261130-r1/final.json` sha256 `363b708a…`(반입 manifest와 같은 값, 로컬 사본 재계산 일치) |
| F1 추가 | — | backend `StartedAt RestartCount` = `2026-11-30T07:36:42.351407794Z 0` |
| F1 추가 | — | frontend 이미지 `710131b51c4f…7752` |
| F1 추가 | — | Flyway 성공 최대 `96`·실패 행 `0`. tee 비교가 아닌 기록 후 비교 |
| F1 추가(계좌 확인 직후) | — | 누적 시험 한도 GET 관문(아래) |
| 그 밖 | SID_LEDGER·정기 점검 설치판 c669ccd·공유 풀·EG/EGS·LIVE1·KEEP·20,200/started_at·BASEX·0 다섯 줄·BTCIN·sc·거래소 UP·계좌·경보·텔레그램·운영자 확인 | **바이트 그대로** |
| F2 | — | **변경 없음.** sha256은 `pins-44ab.json`의 `F2_unchanged_sha256`에 있다. 1회성 `start-sent`·응답 불명 재POST 금지·08:50~08:55 창·시작 확인 조회를 유지한다. F 변수의 새 `M`을 그대로 쓴다 |

SID203 계약(DAILY_SMA20/BTC/H1·20,200·0.995·20,000·손절5·시간청산0·params{}·56일)은 KEEP 원문 그대로다. maxEntries 등 새 옵션은 넣지 않았다.

## 한도 관문(F1 신규) — 앱 실제 응답만 읽는다

`GET /api/v1/trading/trial-cost-cap`을 1회 호출하고 원문을 `cap-f1.json`, 판정을 `cap-f1.txt`에 남긴다. 설정 파일·인증값은 읽지 않는다. 토큰은 기존 F1과 같은 `.env` 한 키 방식이다. 필드가 없으면 0이나 통과로 채우지 않고 멈춘다. 십진수는 Decimal로 읽는다. 다음 중 하나라도 어긋나면 멈춘다.

- `success` true, `enabled` true(문자열 "true"는 거절), `configProblem`·`blockingProblem`·`rowProblem` null
- `capKrw` 50000 · `priorKrw` 9954.18210375 · `feeRate` 0.0025 · `nonMembers` REJECT · `epoch` 2026-10-30T04:16:58Z
- 회원은 정확히 LIVE203·LIVE215·DYNAMIC94 셋이다(누락·추가·중복 거절). 각 `memberValid` true이고 `problems`는 []다.
- `usage`: `includesPriorKrw` true · `unconfirmedRows` 0 · `exceeded` false
- 금액 일관성: `boundKrw = priorKrw + memberRowsBoundKrw`, `remainingBoundKrw = capKrw − boundKrw`(제품 `TrialCostCapView` 주석의 정의, 12af16c0에서 확인), `boundKrw ≥ priorKrw`
- `remainingBoundKrw ≥ 20000 × (1 + feeRate)` = 20,050(SID203 상한 1회 매수)

`boundKrw`가 9,954.18210375원과 같을 것은 요구하지 않는다. LIVE215/DYNAMIC94가 그 사이 정상 매수하면 값이 커진다. 대신 잔여 금액과 일관성으로 판정한다. 이 관문은 제품의 예약 잠금 안 한도 판정을 대신하지 않는 사전 읽기다.

## 직접 경계 시험 — 최종 r4 38/38

대역만 사용한다. git/docker(psql 포함)/curl/sha256sum(STUB-SHA 표식 파일만)/python3(start_66 경보만)을 bash 함수로 가린다. 실행 전에 일곱 이름이 모두 함수인지 확인한다. 정상 경로에서 ssh 호출은 0이다(S1). 정적 검사: F1에 ssh/scp 토큰이 없고, POST는 텔레그램 시험 1건뿐이며, 세션 시작/정지 경로가 없다.

- 정상 P1: rc0·ok-F1·`✅ 한도 관문 … 잔여 40045.81789625 ≥ 20050`
- 핀 H1/H2/I1~I8: HEAD 0e1d2a02·추적 파일 변경·옛 backend 이미지·배포 기록 바이트 변경/없음·StartedAt 변경·재시작 수 1·옛 frontend·Flyway 97/실패 행. 모두 멈추고, 당일 실패 표지가 남으며, ok-F1은 없다. H1에서는 한도 GET도 하지 않는다.
- 한도 C1~C21: 옛 회원(203 비회원)·회원 무효·추가/중복 회원·비활성·비회원 허용·옛 epoch·선행 원가 변경·총한도 100000·설정 문제·미확정 1·금액 모순 2종·잔여 부족·필드 없음 2종·success false·HTML·빈 응답·초과 표시·bool 대신 문자열. 모두 멈춘다.
- 기록 R1~R3: cap-f1.json/cap-f1.txt/flyway-f1.txt를 쓸 수 없으면 멈춘다(R3에서는 한도 GET 전에 멈춘다).
- D1: 같은 날 실패한 뒤 재실행하면 첫 줄에서 거절한다. git은 1회만 호출됐다.

실패 이력: r1은 python -I가 PYTHONIOENCODING을 무시해 cp949 출력 오류로 중단됐다(시험기 결함, result 없음). r2는 36/37로 **실제 결함**을 찾았다. 초안의 Flyway 줄을 원문처럼 `[ "$(… | tee 파일)" = 값 ]`로 쓰면 기록 파일을 쓰지 못해도 값만 맞으면 통과했다. 기록 후 비교로 고쳤다. 정적 검사의 `/start` 오탐(start_66.py)도 고쳤다. r3는 37/38이었다. G1 판정식 결함으로 남은 폴더 이름을 파일로 셌다. r4는 38/38이다.

## 보고할 기존 원문 공백 (수정하지 않음)

**G1 재현:** 원문 F1의 `eg-f1.txt`·`live1-f1.txt`·`keep-f1.txt`·`base-f1.txt`·`s-f1.txt`(sc)는 같은 `[ "$(… | tee …)" = … ]` 형태다. 기록 파일을 쓰지 못해도 비교값이 맞으면 F1이 통과하고 ok-F1을 만든다(r4 G1: eg-f1.txt를 폴더로 둔 경우 rc0). 최소 보완은 이 다섯 줄을 `> 파일` 기록 뒤 `$(cat 파일)` 비교로 바꾸는 것이다. 원문 계약 변경이므로 이 초안에는 넣지 않았다. Codex가 채택 여부를 판단한다. 실제 서버의 홈 디스크 가득 참·권한 오류 같은 상황에서만 차이가 난다.

## 당일 Codex 확인이 필요한 가정 (미확인)

1. 서버 `~/work-batches/readapi-deploy-20261130-r1/final.json`이 반입 manifest 해시 그대로 남아 있는지. 이번 세션에서는 서버를 읽지 않았다. 없거나 다르면 F1이 멈춘다.
2. **EGS·LIVE1·sc 원문 고정값.** 11-28 이후 #204~#215·DYNAMIC94 생성/종료가 있었다. 마지막 필드(알 수 없는 상태 수)와 EMERGENCY_STOPPED 목록, `1|0|…`(활성 REAL LIVE 1·DYNAMIC 0)이 현재 DB와 맞는지 이 초안은 확인하지 않았다. 다르면 F1이 멈추며 그날은 시작하지 않는다. 고칠 때는 현재 읽기 근거로 새 값을 별도 검토한다.
3. StartedAt 핀: 11-30 16:36 이후 backend가 한 번이라도 재기동되면(계획 재기동·docker 갱신 포함) F1은 멈춘다. 의도한 보수 동작이다. 새 재기동이 있으면 그 근거로 핀을 다시 고정하기 전에는 시작하지 않는다.
4. 공유 풀 환경 4값·설치 장부 8bfe8a9·정기 점검 c669ccd 원문 값은 기존 근거 그대로다. 이번 배포에서 바뀌지 않았다는 것은 문서 근거에 따른 판단이고, 오늘 실제로 읽지 않았다.

## N03·경보와 최종 S

- 11-30 10:00 원문 보고는 **🔴 미분류 ERROR1**(CryptoPanicSource 수집 실패 null)이다. 계획 재기동 때문에 22:00 원문이 ⚪가 되더라도 🟢로 바꾸거나 무시하지 않는다.
- F1 원문의 경보 단계는 그대로다. KRW-BLAST 반복 밖의 🔴·⚪·실행 누락이 있으면 운영자 확인 파일은 `다른 것 있음`이 되고, F2가 시작을 거절한다. 위 원문 경보와 당일 현재 확인 결과는 **최종 S 총괄 판단 항목으로 따로** 남긴다. 뉴스 분류 후보(§3)가 수용돼도 원문 판정을 소급해 바꾸지 않는다.
- 날짜와 창은 12-01 계약을 그대로 인용한다(F1 08:30~, F2 08:50~08:55, `START_DATE=2026-12-01`). 실제 시작 여부는 Codex가 당일 F1·계좌·보호·경보·휴대폰 수신 근거로 판정한다. `final_S`는 미확정이다.
