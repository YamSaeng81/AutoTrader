# W1 아침 실행 준비 — 체크리스트·블록 출처·F1 패키지 검사기 (Claude 제출, 운영0)

2026-12-01 KST(야간). [야간 지시](../overnight-order-20261130/README.md) W1. SSH·서버·F1/F2·텔레그램·POST·cron 0. 전체 회귀·jar·브라우저·기존 38/root12 시험은 반복하지 않았다.

| 파일 | 내용 |
|---|---|
| [CHECKLIST.md](CHECKLIST.md) | 아침 한 장: 원문 확인 → 관측 판독 → F1 → BTC → 경보·휴대폰 → F2 1회 → 확인 → F2-1 → F3 → 10:00/F3-2. 단계마다 담당·입력·통과 근거·실패 조치. 블록 출처표(§2) |
| `runbook_blocks.py` | 커밋 원문에서 RUNBOOK ```bash 블록 16개와 OPS `### 3-1.` 블록의 sha256을 계산한다(파일 쓰기·실행 없음) |
| `blocks-62c673df.json` | 위 결과. 16블록 모두 review-7fea1b89 `n06-blocks.json`과 같다. b78ccadd·bcb23ffa에서 계산한 결과도 같다. OPS 3-1 = `d158e836…` |
| `check_f1_package.py` | 로컬 F1 준비본 검사기. 종료값 0은 `MATCHES_ADOPTED_PACKAGE`, 1은 `REJECT`다. 파일을 쓰지 않는다. F1 통과나 시작 승인 표지가 아니다 |
| `test_check_f1_package.py` | 직접 경계 시험. 파일 입력만 쓴다 |
| `test-r1.console.txt` | **실패 회차**(빈 `test-r1/` 폴더만 생겨 커밋 대상 없음). 시험기 결함이다. 사례 이름(따옴표·괄호)을 Windows 폴더 이름으로 써서 mkdir이 WinError 123으로 중단됐다. 검사기 판정은 없다 |
| `test-r2/result.json`, `test-r2.console.txt` | **30/30.** 폴더 이름을 `cNN`으로 바꾼 것만 고쳤다 |

## 검사기가 확인하는 것

- 파일 4개(F변수·F1·F2·pins)가 있는지 확인한다. 각 파일의 sha256이 채택값과 같아야 한다(`c30df7ab`/`6c71e2a7`/`6df86890`/`15fbf975`).
- 인코딩을 확인한다. UTF-8이어야 하고, BOM과 CR이 없어야 하며, 마지막 줄이 LF로 끝나야 한다.
- 알려진 다른 판을 이름으로 구분해 거절한다.
  - CRLF 실패본 `f1-record-safe`(`629e83ff`)
  - Claude 초안 `86727b5a`
  - 옛 `F1-d81b`
- 본문 고정값을 확인한다.
  - F 변수: `M=~/start-sid203-44ab`, NEW=44ab73de, START_DATE=2026-12-01
  - F1: 이미지·StartedAt·frontend·final.json 해시, 한도 50000·9954.18210375·0.0025, epoch, 회원 셋
- 옛 핀(0e1d2a02·2c5d8427·maint-v172·d81b)이 남아 있으면 거절한다.
- pins.json의 모든 기대 키를 타입까지 확인한다. 키가 없으면 거절하고 0으로 채우지 않는다. 문자열 `"0"`도 거절한다. 다음도 확인한다.
  - `execution_approved` false, `F1_executed`/`F2_executed` false
  - files 해시가 실제 파일 해시와 같은지
- `stage.json`이 있으면 다음을 확인한다: `FILES_STAGED_NOT_EXECUTED`, 경로가 `…-lf1`로 끝남, 해시 4개, 구문 3, 미실행.
- `--declared-path`가 채택 경로 두 표기 중 하나가 아니면 거절한다. 이 경로는 문자열로만 비교하고 실제로 열지 않는다.

## r2 사례 (30/30, rc0)

- 통과 4건
  - P1: 채택본
  - P2: 채택본 + 서버 stage.json
  - P3/P4: 채택 경로를 `~`와 절대경로로 선언
- 거절 26건
  - 파일 없음·빈 파일: F1·pins 없음, F2 빈 파일
  - 인코딩·잘림: F1 CRLF, BOM, 절반 잘림, F2 비UTF-8, 마지막 LF 없음
  - 다른 판: CRLF 실패본, Claude 초안, d81b
  - 변조: 1바이트 변조, F변수 옛 기록 경로
  - pins.json: record_dir 변경, 재시작 수 없음, 재시작 수 `"0"`, 회원 추가, files 해시 다름, 실행 승인 true, 깨진 JSON
  - stage.json: CRLF 경로, 실행됨, 상태 다름
  - 선언 경로: CRLF 실패 경로, f1-record-safe
  - 폴더 없음
- 각 거절 사례에서 기대한 사유 문구가 실제 사유에 있는지까지 확인했다.

실측 대상은 로컬 채택본 `review-claude-followup-20261130/f1-record-safe-lf`뿐이다. 결과는 `MATCHES_ADOPTED_PACKAGE`이다. 서버 사본은 읽지 않았다. 서버 파일이 채택본과 같은지는 Codex가 당일 sha256으로 확인한다.

## 한계

- F2-1 원문 블록은 꺼낸 `cron-switch.sh`의 해시를 출력하지만, 다르다고 멈추지는 않는다. 꺼내기와 실행을 나눌지는 root가 정한다. 블록은 고치지 않았다.
- 검사기는 파일이 같은지만 본다. 운영 상태·DB·계좌 값이 고정값과 맞는지는 당일 F1이 판정한다.
