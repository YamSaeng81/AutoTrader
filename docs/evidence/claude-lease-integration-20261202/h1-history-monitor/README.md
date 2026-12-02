# HISTORY_SQL 수정과 감시 임대 연결 — 새 감시 사본

원천은 수용된 R1 사본 [claude-followup-20261202/r1-rotation-quiescent](../../claude-followup-20261202/r1-rotation-quiescent/README.md)이다. 원문·체크섬·r1/r2 폴더는 고치지 않았다.

- 복사 직후 9개 파일이 원본과 바이트 일치했다([runs/copied-from-r1-sha256.txt](runs/copied-from-r1-sha256.txt)).
- 이 폴더에서 바뀐 파일은 둘이다.
  - `cont_runner.py`: HISTORY_SQL 두 줄([diff](runs/cont_runner-r1-to-h1.diff))
  - `cont_monitor.py`: 임대 훅([diff](runs/cont_monitor-r1-to-lease.diff))
- 새 파일은 `lease_api.py`, `lease_keeper.py`, `test_lease_keeper.py`다.
- `safe_api.py`·`pair_ledger.py`·`pair_monitor.py`·`test_cont.py`는 바이트 그대로다.
- `make_manifest.py`·`manifest.json`은 만들지 않았다. 실행본으로 쓰려면 Codex가 핀·manifest를 다시 고정한다.

## 1. HISTORY_SQL

```sql
'active',  ... AND (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE   -- NULL·목록 밖도 미결로 센다
'open_positions', ... AND (status = 'CLOSED') IS NOT TRUE                   -- NULL·CLOSED 밖 전부
```

- 회계 대기(`fill_accounting_pending`)·정리 대기(`done_at IS NULL`)·started_at·#215/#203 조건은 그대로다.
- 제품이 실제로 쓰는 주문 상태는 9개다(PENDING·INTENT_READY·SUBMITTING·UNKNOWN·SUBMITTED·PARTIAL_FILLED·FILLED·CANCELLED·FAILED). 종결 목록 3개가 지시와 같다.
- FAILED/CANCELLED를 종결로 보는 것은 "시작 검사에서 진행 중이 아니다"라는 뜻뿐이다. **무체결 확정을 주장하지 않는다.**
- HISTORY는 예비 잔여 검사다. 이후의 정산·계좌 인수를 대체하지 않는다.

**고정 V96 격리 PG 새 1묶음**([run_history_sql_h1.py](history-sql-pg/run_history_sql_h1.py), 원문 [history-sql-h1.json](history-sql-pg/history-sql-h1.json)):

- 46e78907 V1~V96 95개를 기존 해시 목록과 95/95 대조한 뒤 적용했다(오류 0).
- 이미지 `b2618032…`, `--network none`, 각 경우 BEGIN…ROLLBACK, 끝난 뒤 표 0행·컨테이너 삭제.
- 수정 전 SQL(`e6f05477…`)과 수정 SQL(`c42783df…`)을 같은 경우에 함께 돌렸다.

| 경우 | 수정 전 | 수정 후(기대) |
|---|---|---|
| 정상 빈 세션 | 통과 | 통과 ✔ |
| 정상 종결: FILLED + CLOSED **잔량 0.5** + 정리 완료 | 통과 | 통과 ✔ |
| CANCELLED·FAILED 주문 | 통과 | 통과 ✔ |
| 포지션 status NULL | **통과** | 차단 ✔ |
| 포지션 목록 밖(`OPENING`) | **통과** | 차단 ✔ |
| 주문 목록 밖(`PARTIALLY_FILLED`, 소문자 `filled`) | **통과** | 차단 ✔ |
| 주문 state NULL — V96 그대로 | INSERT 거절(NOT NULL) | INSERT 거절 ✔ |
| 주문 state NULL — 트랜잭션 안 NOT NULL 해제(가정 시험) | **통과** | 차단 ✔ |
| 유지: SUBMITTED / FILLED 회계 대기 / CLOSED 정리 대기 | 차단 | 차단 ✔ |

결과는 12/12다([콘솔](runs/history-sql-h1-r3-console.txt)). 앞선 r1·r2 실패는 시험기 문제(CRLF 해시, 확장 미생성, 초기화 재기동 경합)이고, 원문을 보존했다.

## 2. 감시 임대 연결

| 파일 | 역할 |
|---|---|
| `lease_api.py` | localhost 어댑터. `GET /api/v1/trading/supervision-lease`와 `POST …/renew` **두 경로만** 허용한다. 본문은 고정 5키, TTL은 `type is int` 1~90, 대상은 `DYNAMIC:94` 고정. 409는 제품 오류 코드로 바꾼다. 정지·청산 경로는 없다 |
| `lease_keeper.py` | 30초마다 갱신(TTL 90). 아래 원칙 참고 |
| `cont_monitor.py` | 설정 키 `lease`(선택)를 추가했다. 정지 사유가 없는 반복의 끝에서만 `keeper.tick` 호출. `lease`가 없으면 갱신하지 않고, 제품 임대가 켜져 있으면 #94 신규 매수가 막힌 채로 남는다(안전 쪽) |

`lease_keeper.py`의 원칙:

1. **감시가 건강할 때만** 부른다. 다음 중 하나라도 아니면 API를 부르지 않고 실패로 기록한다.
   - 보조 감시 heartbeat 30초 이내
   - DB·한도 읽기 신선
   - 최근 핀 일치
   - armed
2. 커널 boot_id와 제품 `productBootId`가 실행 설정의 **수용값**과 같아야 한다. 다르면 GET/POST를 하지 않는다. 새 값을 자동 수용하지 않는다.
3. 실패는 1회부터 `lease.jsonl`·`alerts.jsonl`에 남긴다(`action: NONE`). 마지막 성공 기한(보낸 시각 + 90초)은 실패로 늘리지 않는다.
4. 조회·갱신 실패나 만료만으로는 정지·청산 POST를 보내지 않는다.

**실행 설정 `lease` 키**:

```json
{"holder": "...", "review_pin": "<64 hex>", "accepted_product_boot_id": "<GET으로 읽고 운영자가 수용한 UUID>", "accepted_kernel_boot_id": "<수용한 /proc/sys/kernel/random/boot_id>"}
```

자동 부팅 서비스는 등록하지 않았다. 재부팅·backend 재기동 뒤에는 운영자가 새 값을 확인하고 새 실행 설정으로 다시 시작한다. 옛 표지·옛 설정으로는 갱신되지 않는다.

**시험**(`python -I`, 외부 호출 0):

| 파일 | 결과 | 내용 |
|---|---|---|
| [test_lease_keeper.py](runs/lease-keeper-r1.txt) | **13/13** | 어댑터 허용 목록·TTL 형(bool/0/91/실수/문자열)·정지 경로 거절, 409 코드 매핑, 설정 검증, 30초 주기·보낸 시각 기준 기한, 실패 시 기한 유지·경보·정지 0, 건강하지 않으면 API 0, 기동 ID/커널 불일치는 POST 0·자동 수용 0, 실제 `cont_monitor.loop` 안 150초 갱신 5회·제어 POST는 시작 1회뿐, 갱신 실패 40반복에도 정지 0, 보조 감시 없음은 임대 0 + 기존 WATCHDOG_LOST 정지 그대로, 제품 재기동(새 boot)은 POST 0·정지 0 |
| [기존 test_cont.py](runs/existing-test_cont-r1.txt) | 34/34 | 훅 추가 뒤 기존 회귀 |
| [기존 test_r1_quiescent.py](runs/existing-test_r1_quiescent-r1.txt) | 7/7 | R1 자정 대조 |

**보장하지 않는 것**:

- 감시가 동시에 소실되면 최대 90초 동안 잔여 승인이 가능하다.
- 이미 승인된 미제출 의도는 취소하지 않는다.
- 제품 쪽 판정 정확성은 이 대역이 아니라 web-api `SupervisionLeasePgTest`가 본다.
