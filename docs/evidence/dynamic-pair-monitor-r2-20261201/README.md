# #94 병행 감시기 r2 — R1 소유 분류 NULL 안전 보완 (Claude 제출, 운영 0)

[검토 R1](../review-pair-monitor-20261201/REVIEW.md)에 대한 보완이다. 기존 후보 [r1 `6c258328`](../dynamic-pair-monitor-20261201/README.md)과 그 근거는 수정하지 않았다. 계약·운용 기한·남은 실행 조건은 r1 README와 같고, 아래 차이만 있다. 서버 접속·배포·시작·주문은 0회다. 전체 회귀·빌드는 반복하지 않았다(제품 변경 없음).

## 차이

실행 파일 7개 중 **`pair_monitor.py`만 바뀌었다**(`f08ce224…`). 나머지 6개는 r1과 바이트가 같다(`cmp` 확인, 해시는 `package-dry-run.json`). 차이 원문은 `pair_monitor-r1-to-r2.diff`에 있다.

- 소유 분류를 `owner_join(a)`·`owner_class(a)` **한 곳에 정의했다**. 주문·포지션·정리 대기 행을 다음 네 가지로 나눈다.

  | 분류 | 조건 |
  |---|---|
  | `MEMBER` | `LIVE`+203+세션 `REAL`, 또는 `DYNAMIC`+94+세션 `REAL` |
  | `FOREIGN_REAL` | 종류와 세션 모드가 일치하는 다른 REAL |
  | `PAPER` | `LIVE`+세션 `PAPER`, 또는 `DYN_PAPER`+세션 `PAPER` |
  | `UNKNOWN` | 그 밖의 전부: 종류 NULL, 세션 ID NULL, 없는 세션, `DYNAMIC` 종류가 PAPER 세션을 가리킴, 알 수 없는 종류 |

  각 조건은 `(식) IS TRUE`일 때만 참이다. 그래서 NULL이 섞이면 MEMBER/REAL/PAPER로 분류되지 않고 UNKNOWN이 된다. 확인된 PAPER는 REAL로 바꾸지 않는다.
- 네 집계 모두 `owner_count_sql`로 **FOREIGN_REAL+UNKNOWN**을 센다.
  - `foreign_buys`: 감시 준비 이후의 BUY
  - `foreign_active`: 진행 중 상태의 주문
  - `foreign_open_positions`: OPEN·CLOSING 포지션. r1은 세션이 확인된 REAL만 셌다.
  - `foreign_cleanup`: 정리 대기. 이제 같은 분류로 센다.
- 판정 함수(`decide`·`arm`)는 바꾸지 않았다. 집계가 0이 아니면 기존 규칙대로 `FOREIGN_SPENDING` / `FOREIGN_ACTIVITY` / `FOREIGN_ACTIVITY_BEFORE_START`가 된다.
- 범위는 넓히지 않았다. 과거에 종결된 고아 행(FILLED·CLOSED·정리 완료)은 세지 않으므로 시작을 막지 않는다. `created_at`이 NULL인 종결 매수는 "감시 준비 이후"로 입증되지 않아 `foreign_buys`에 넣지 않는다. 같은 행이 진행 중 상태면 `foreign_active`로 잡힌다.

## 검증

- **격리 PG 25/25 통과**(`pg_owner_check.py` → `pg-owner-results.json`).
  - 새 임시 DB `pair94_owner_check_20261201`에 고정 44ab73de 마이그레이션 V1~V96(95개)을 적용하고 합성 행만 넣었다. 끝난 뒤 DB 삭제를 확인했다.
  - 각 경계마다 **실제 수정 SQL** `snapshot_sql`의 결과를 `decide`에 그대로 넣어 판정을 확인했다. 시작 전 경계는 실제 SQL로 `arm`을 실행해 확인했다.
  - 고정 스키마에서 `order.session_kind`와 `position.session_kind`는 NOT NULL이다. "종류 NULL" 경계와 "없는 세션 ID" 경계를 만들려고 **임시 DB에서만** NOT NULL 제약과 세션 FK를 풀었다. 원래의 FK·NULL 허용 목록은 결과 파일 `notes`에 남겼다.
  - 통과 경계:
    - 주문 · 감시 준비 이후 매수 → `FOREIGN_SPENDING`: LIVE 세션 ID NULL, DYNAMIC 세션 ID NULL(진행 중), 종류 NULL, 없는 LIVE 세션, 확인된 외부 REAL(216), DYNAMIC 종류가 PAPER 세션을 가리킴
    - 주문 · 진행 중 → `FOREIGN_ACTIVITY`: 종류 NULL+ID 94, 없는 DYNAMIC 세션의 매도, 알 수 없는 종류 `XYZ`+ID 203, `created_at` NULL
    - 포지션 → `FOREIGN_ACTIVITY`: 세션 ID NULL OPEN, 없는 세션 CLOSING, 종류 NULL OPEN
    - 정리 대기 → `FOREIGN_ACTIVITY`: 없는 세션, 알 수 없는 종류
    - 0으로 유지되는 경우:
      - 정상 203/94 활동: 203 진행 중 매도, 94 매수·보유, 94 정리 대기
      - 확인된 PAPER 주문·포지션(DYN_PAPER 60, LIVE PAPER 300)
      - 과거 종결 고아 행. 이 행들이 있어도 실제 SQL로 `arm`이 통과한다.
    - 시작 전: 소유 불명 OPEN 포지션이 있으면 `arm`이 `FOREIGN_ACTIVITY_BEFORE_START`로 거절한다.
    - 시험 행을 정리한 뒤 다시 0이 된다.
- **같은 경계를 r1 SQL에 적용한 대조: 15/25**(`pg-owner-results-r1-baseline.json`). 빠진 10건은 세션 ID NULL(LIVE·DYNAMIC), 종류 NULL(매수·진행 중·포지션), `created_at` NULL 진행 중, DYNAMIC→PAPER 불일치, 소유 불명 OPEN·CLOSING 포지션, 시작 전 소유 불명 포지션 거절이다. 검토의 지적을 PostgreSQL에서 재현했다.
- **합성 38/38 통과**(`test-results.txt`). 시험 파일은 r1과 같다. 외부 호출은 0회다.

## 남은 실행 조건

r1 README의 "남은 실행 조건"과 검토의 운용안 판단을 따른다. 배치 이름 규칙(`pair94-20261201-rN`)·잠금·차단 경로도 같다. Codex는 패키지를 이 r2 폴더에서 만든다(`python -I launch_pair.py` dry-run의 `pair_monitor.py` 해시가 `f08ce224…`인지 확인). 운영 SQL을 실제 서버에서 실행해 본 근거는 아직 없다. 첫 서버 읽기는 발사기 원격 점검(probe)이다.
