# R1 — 조용하지 않은 자정 대조

지시: [후속 지시 R1](../../review-claude-overnight-20261202/CLAUDE.md). 반례: [REVIEW §3 R1](../../review-claude-overnight-20261202/REVIEW.md), [rotation-repro.json](../../review-claude-overnight-20261202/rotation-repro.json).
운영 SSH·DB·계좌·주문·설정·배포 0.

## 사본과 원문 보존

- 이 폴더는 연속 감시 후보 `dynamic94-continuous-20261201/`의 **새 사본**이다.
- 복사 직후 8개 파일이 원본과 바이트 일치했다([runs/copied-sha256.txt](runs/copied-sha256.txt)).
- `pair_ledger.py`(`4822992b…`)·`pair_monitor.py`(r2 `f08ce224…`)·`safe_api.py`·`cont_runner.py`·`test_cont.py`·게이트 파일은 **그대로**다.
- 바뀐 파일은 `cont_monitor.py` 하나(`78453ae4…`)이고, 원본 후보 폴더와 r2 원문은 고치지 않았다.
- 차분: [runs/cont_monitor-original-to-r1.diff](runs/cont_monitor-original-to-r1.diff).

## 수정

`reconcile_now`가 `pl.reconcile`을 바로 부르던 것을 새 함수 `rotation_reconcile(baseline, point)`로 감쌌다.

**조용하지 않은 구간**:

- 기준점이나 현재 시점의 `quiescent`가 **정확히 `True`가 아니면**(False·누락·`'true'` 같은 문자열) 네 칸을 **모두 DEFERRED**로 둔다. other_holdings도 포함한다.
- `pl.reconcile`은 호출하지 않는다.
- 이때 관측된 기타 보유 차이는 `other_changed_unjudged`에 참고로만 남긴다. 일치로도 불일치로도 바꾸지 않는다.

**조용한 구간**: 기존 그대로 `net_of_dyn94` → `pl.reconcile`이다. 정적 불일치는 MISMATCH → `RECONCILE_MISMATCH` 정지 1회다.

**원인**: `pl.reconcile`은 quiescent 검사보다 먼저 other_holdings를 비교한다.

- 종료 후 대조용 함수를 실시간 회전에 재사용했다.
- 그래서 "거래소 체결 반영 → DB 반영" 사이의 정상 구간이 외부 활동으로 판정됐다.
- `pair_ledger.py` 원문을 고치는 대신 새 래퍼에서 먼저 분기했다(지시: 기존 원문 바이트 유지).

## 시험 — `python -I test_r1_quiescent.py` (외부 호출 0)

같은 시험을 원천만 바꿔 두 번 돌렸다. 하네스는 그 원천의 `test_cont.py`를 그대로 import한다.

| 회차 | 원천 | 결과 |
|---|---|---|
| [수정 전](runs/r1-before-original-candidate.txt) | `R1_SRC=../../dynamic94-continuous-20261201` | 7건 중 **실패 3·오류 2**. 결함 재현 |
| [수정 후](runs/r1-after-fixed-copy.txt) | 이 폴더 | **7/7** |

수정 전 오류 2건의 실제 경로는 [r1-before-posts-probe.json](runs/r1-before-posts-probe.json)이다. 자정 회전 대조가 `other_holdings=MISMATCH`가 되어 **정지 POST가 실제로 나갔다**(`[start, stop]`). 이어 가짜 세계에서 진행 중 주문 때문에 `CLOSING_UNCONFIRMED`가 났다.

| 경계 | 수정 후 |
|---|---|
| 총괄 반례 그대로(계좌 SOL 도착, DB 포지션·주문 없음, quiescent=false) | 전체 DEFERRED |
| quiescent 누락 / 문자열 `'true'` | 전체 DEFERRED(조용함으로 보지 않음) |
| 조용한데 장부 밖 SOL(단위) | other_holdings MISMATCH |
| **자정 반복**: SOL 일부 도착·DB SUBMITTED(자정 전) → 부분 체결(회계 대기) → 정산·포지션 OPEN(자정 후 약 3분, 정산 유예 900초 안) | 정지 POST **0**. 첫 대조 보류 → 재시도에서 네 칸 **MATCH 회복**. #94 RUNNING·보유 유지·차단 0 |
| 자정 반복: 정산이 오지 않음(5분) | other_holdings DEFERRED로 남음. MATCH로 채우지 않음. 정지 POST 0 |
| 자정 반복: **조용한 실제 외부 SOL 잔량** | `RECONCILE_MISMATCH` **정지 1회**(`[start, stop]`)·차단·final REVIEW_REQUIRED |

장기 미정산은 이 대조가 아니라 기존 `SETTLEMENT_UNRESOLVED`(900초)가 맡는다. 이번에 바꾸지 않았다.

**변경 경로를 지나는 기존 시험**: `test_cont.Rotation`·`TakeoverRotation` 두 클래스를 수정 사본에 1회 돌렸다.

- [r1](runs/r1-existing-rotation-classes-r1-harness-import-defect.txt): `-I`가 현재 폴더를 sys.path에서 빼서 import에 실패했다. **시험기 결함**이다.
- [r2](runs/r1-existing-rotation-classes-r2-fixed-copy.txt): 경로를 지정해 **7/7**.

기존 34건 전체는 반복하지 않았다.

## 남은 것

- 새 사본의 `make_manifest.py`·`manifest.json`은 만들지 않았다. 실행 사본으로 쓰려면 Codex가 manifest를 다시 만든다.
- 재부팅 공백(R2)은 이 수정과 별개다. [R2 설계](../r2-reboot-gap/README.md)를 본다.
