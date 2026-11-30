# W2 야간 관측 파일 판독기·아침 요약 틀 (Claude 제출, 운영0)

2026-12-01 KST(야간). [야간 지시](../overnight-order-20261130/README.md) W2. 서버 배치 `dec-observe-20261130-r1`은 바꾸거나 다시 만들지 않았다. 네트워크·SSH·서버 읽기는 0이다. 운영 파일을 자동으로 찾아 읽는 기능도 없다.

## 사용

```
python -I read_observation.py <회수 폴더> --out <새 결과 폴더> --now <UTC ISO> \
  [--manifest <회수 manifest.json> --manifest-prefix dec-observe-20261130-r1/] [--label 실측|합성]
```

- 입력 폴더는 읽기만 한다. 결과 폴더가 이미 있으면 rc2로 멈추고 덮어쓰지 않는다.
- 출력은 `summary.json`과 `summary.md` 두 파일이다. 표준출력에는 상태 한 단어만 낸다.
- `--now`에는 판독 시각을 명시한다. 진행 중과 완료 미확인을 가르는 기준이다.
- 출처 해시는 `observe.py`의 sha256 `2891822a…`로 고정돼 있다(`dec-readiness-20261130/observe.py`와 같음).

## 판정 우선순위

| 순서 | 조건 | 상태 |
|---|---|---|
| 1 | `error.json`이 있음(final이 있어도) | `STOPPED_WITH_ERROR` |
| 2 | source/launch/observe.py 해시 다름, manifest·보고 파일 해시/크기 불일치, JSON 손상 | `INTEGRITY_FAILED` |
| 3 | final은 있으나 `.uncommitted`·누락 파일·22시 보고 회수 기록 없음 | `INCOMPLETE_FILES` |
| 4 | final `OBSERVATIONS_FINISHED`(보고·아침 파일 확인) / `OBSERVATIONS_INCOMPLETE` / 파일과 모순 | 그대로 / `FINAL_CONTRADICTS_FILES` |
| 5 | final 없음, `--now` < 23:00Z+2분 | `IN_PROGRESS` |
| 6 | final 없음, 기한 뒤 | `COMPLETION_UNCONFIRMED` |

- PID는 판정에 쓰지 않는다(`pid_used_for_status: false`).
- 어떤 상태도 거래 시작 GO가 아니다(`not_a_trading_go: true`). `OBSERVATIONS_FINISHED`는 배치의 읽기 단계가 끝났다는 뜻뿐이다.

## 요약에 들어가는 것

- **관측 범위:** 첫·마지막 스냅샷 시각, 샘플 번호 누락, 시각 순서 위반, 450초를 넘는 샘플 간격, state의 마지막 갱신 시각을 담는다. `continuous: false`로 적어 연속 감시로 쓰지 않는다.
- **현재 관측:** 스냅샷마다 다음을 담는다.
  - backend 이미지·StartedAt·재시작 수, frontend 이미지
  - health
  - 누적 사용 상한·잔여(Decimal 문자열), 미확정 행 수, 초과 여부
  - 한도 회원
  - SID203·REAL 활동(db)
  - 고정값과 다른 항목. 이런 스냅샷은 상단 `snapshots_differing`에 모은다.
- **보고 원문 판정:** 회수 판정(`CAPTURED_NOT_ADJUDICATED`), 원문 머리줄, 🔴/⚪ 줄을 원문 그대로 다른 칸에 옮긴다. 정정하거나 소급하지 않고, 🟢로도 바꾸지 않는다.
- **수집하지 않은 값:** P0 시계, 계좌 KRW/BTC, 경보 네 갈래, 휴대폰 수신, N03 판정. 이 값들은 만들어 넣지 않는다.

## 직접 경계 시험 — 합성 사본 1묶음

| 회차 | 결과 | 비고 |
|---|---|---|
| `test-r1` | 20/20 | 상단 집계 칸을 추가하기 전 판 |
| `test-r2` | **20/20** | `snapshots_differing` 칸 추가 뒤 판. 두 사례에 그 칸을 확인하는 단언을 더했다. 같은 묶음을 두 번 돌린 것은 이 변경 때문이다 |

- 저장소의 실측 회수본(11-30 16:40 KST 회수, 샘플 0)은 임시 사본으로만 읽었다. 원본 트리 해시가 불변임을 확인했다(O20).
- 사례 구성
  - O1: 실측 회수본 사본, manifest 10/10 일치 → `IN_PROGRESS`. `--now` 20:00Z는 가정 시각이다
  - O2: 같은 사본, 기한 뒤 → `COMPLETION_UNCONFIRMED`. 22시 보고 회수 기록이 없다고 표시
  - O3: 합성 완료 → `FINISHED`. GO 아님, 원문 10시 🔴·22시 ⚪ 유지
  - O4·O5: error 우선
  - O6: `.uncommitted`
  - O7~O10: 해시·손상
  - O11: 샘플 번호 누락·900초 간격
  - O12: final INCOMPLETE
  - O13·O14: 진행 중 / 완료 미확인
  - O15: health DOWN·재시작·SID203 RUNNING을 숨기지 않음
  - O16: final은 완료인데 보고 없음
  - O17: 순서 위반
  - O18: 결과 폴더 있음 → 멈춤
  - O19: 입력 없음
- 모든 사례에서 입력 트리가 바뀌지 않았다.
- 예시 출력 `test-r2/example-O3-synthetic/`은 **합성**이며 운영 실측이 아니다. `example-O1-real-copy/`는 실측 회수본을 가정 시각으로 읽은 것이며, 새 실측이 아니다.

## 아침 요약 틀 (07:55 회수본이 오면 Codex가 채운다)

```
야간 관측 판독(<판독 시각 KST>, 입력=<회수 폴더>·manifest <있음/없음>)
- 상태: <status> — GO 아님
- 관측 범위: <첫>~<마지막> UTC, 스냅샷 <n>(샘플 <m>), 누락 <…>, 간격 <…> — 연속 감시 아님
- 고정값과 다른 스냅샷: <없음/목록>
- 보고 원문: 10:00 <머리줄> / 22:00 <머리줄 또는 회수 기록 없음> — 판정은 최종 S 항목
- 수집 안 됨: P0 시계·계좌·경보 네 갈래·휴대폰·N03 판정 → 당일 F1·운영자 확인에서
```

## 보충 — Codex 회수본(d0b60ac1, 12-01 08:10 커밋) 파일 판독 (08:22 KST)

`assemble_recovered.py`로 `morning-status-20261201`의 회수 파일을 판독기 입력으로 재구성했다. 서버는 읽지 않았다.

- **원문 바이트:** 다음은 해시를 대조한 원문 그대로다.
  - 샘플 182개: zip의 이름·해시를 회수 manifest와 대조
  - 22시 보고 4개: `server-hashes.json`과 대조
  - source·launch·initial·10시 보고: 11-30 서버 기록 사본
- **재직렬화:** state·morning·final·22시 보고 메타는 `status.json`의 `overnight` 값을 다시 쓴 것이다. 원문 바이트가 아니다.

| 회차 | 입력 | 결과 |
|---|---|---|
| `real-1201-r1` | 위 재구성 + 11-30 16:40 회수 manifest | `INTEGRITY_FAILED`(state.json 1건). **입력 조합 오류다.** 16:40에 고정한 state.json 해시를 07:55 뒤 state와 대조했다. 서버나 회수본의 결함이 아니다. 보존만 한다 |
| `real-1201-r2` | 같은 재구성, manifest 미사용 | **`OBSERVATIONS_FINISHED`**. 스냅샷 184개(초기 1·샘플 182·아침 1). 범위 07:38:33~22:55:10 UTC(16:38~07:55 KST). 번호 누락·순서 위반·450초 넘는 간격 0. 고정값(이미지·StartedAt·재시작0·health UP·사용 상한 9,954.18210375·미확정0·회원 셋·SID203 CREATED/REAL 무활동)과 다른 스냅샷 0. error 없음 |

- 보고 원문은 다음과 같다. 10:00은 `🔴 이상 1건`이다. 22:00은 `⚪ 판정 불가 — 수집 실패 1건`(16:36 재생성 전 로그가 집계 밖, 계획 재기동 🔴 줄)이다. 그대로 두며 🟢로 바꾸지 않는다.
- 이 판독은 Codex `night-summary.json`(182/182 UP·불변·무활동·공백 0)과 같은 결론이다.
- 결론은 관측점에 대한 판정이다. 연속 감시가 아니고 시작 GO도 아니다.
- 계좌·휴대폰·경보 네 갈래·P0 시계는 이 파일들에 없다. 당일 F1과 운영자 확인에서 본다.
