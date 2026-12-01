# Claude 후속 제출 — 12-02 (R1→R2→R3→R4→후순위)

지시: [review-claude-overnight-20261202/CLAUDE.md](../review-claude-overnight-20261202/CLAUDE.md). 근거: [REVIEW](../review-claude-overnight-20261202/REVIEW.md).

**운영 SSH·DB·계좌·주문·설정·배포 0.**

- 로컬 도커는 R2의 HISTORY_SQL 1묶음에만 썼다. 일회용 `--network none` 컨테이너였고 실행 뒤 삭제했다.
- 이전 34건·13건·25 PG·전체 회귀·jar·FE 빌드는 반복하지 않았다.
- 원본 후보 폴더(`dynamic94-continuous-20261201`, `cause-summary-20261201`)와 r2 원문은 바이트 그대로다.
- 모든 제품 후보는 로컬 가지이며 원격에 push하지 않았다.

| 항목 | 상태 | 핵심 결과 | 근거 |
|---|---|---|---|
| **R1** 조용하지 않은 자정 대조 | 보완 제출 | 새 사본 `cont_monitor.py`에서 quiescent≠True면 other_holdings까지 전체 DEFERRED. 총괄 반례 재현: 수정 전 5/7 실패(일시 구간 정지 POST 실제 발생) → 수정 후 **7/7**. 일시 진행 구간 정지 POST 0·재시도 MATCH 회복, 정적 외부 잔량 정지 1회. 기존 회전 시험 7/7 | [r1-rotation-quiescent/](r1-rotation-quiescent/README.md) |
| **R2** 재부팅/재기동 공백 | 설계 제출(구현·서비스 등록 0) | 권고: 제품 `reserveForBuy` ①-5 lease 관문(94 신규 매수만, 제품 boot_id 결속) + 감시기 부팅 인수 순서. 재기동 직후 신규 매수 0은 서비스 기동 순서와 무관. 감시 프로세스 둘 다 소실 시 공백 상한은 TTL(0 아님). 모형 대역 r1 19/20(모형 결함 1) → r2 **20/20** | [r2-reboot-gap/](r2-reboot-gap/README.md) |
| R2 HISTORY_SQL | 1묶음 확인 | 고정 V96(46e78907 V1~V96) 격리 PG에서 문법·열 확인, 13경우 실행. **결함 후보 2**: `position.status` NULL, 목록 밖 주문 상태가 미결 0으로 세어져 시작 검사 통과. 수정 SQL은 미실행 후보 | [history-sql-pg/](r2-reboot-gap/history-sql-pg/history-sql-r1.json) |
| **R3** GRID 최종 신호 영향 | 재현 `1de7de28` + 후보 `56af1fe6` | 실제 CMI_V2 기본 프리셋·엔진 기본 파라미터, 합성 200시드 40,000평가에서 지속≠재기동 **27건**(전부 지속 HOLD/재기동 약한 BUY). 24건은 **최종 HOLD였던 투표**가 레벨을 잡은 경우, 3건은 최종 BUY(가드 미체결 순서). 후보: 복합 투표 성분 GRID만 상태 없음 → 분기 0, 단독 GRID dedup 불변. 관련 시험 통과, 기존 기대 실패 1 유지 | [r3-grid-composite/](r3-grid-composite/README.md) |
| **R4** 원인 집계 결측 | 보완 제출 | 정산 필드 누락·포지션 상태 불명을 미확정으로, 확정 부분합 분리, 주문 기록 수와 외부 제출 확인 수 분리. 수정 전 15/17 실패 → **17/17**. 12-01 원천 1건 기존 수치 불변 | [r4-cause-summary/](r4-cause-summary/README.md) |
| 후순위 STRICT·목록 | 후보 `248e44a6` | STRICT DEPRECATED → LIVE·DYNAMIC REAL 신규 생성 직접 거절(PAPER·기존 세션 불변). DAILY_SMA20 `LIMITED_TEST`·TEST_TIMED `TEST_TOOL`(구현됨, 일반 생성 목록 밖). 새 6/6·관련 27/27 | [r5-strict-metadata/](r5-strict-metadata/README.md) |

## 후보 SHA

| 가지 | SHA | 기점 | 작업 사본 |
|---|---|---|---|
| `test/grid-composite-impact-7ec8ec6c` | `1de7de28` | 7ec8ec6c | `D:/tmp/strat-46e78907` |
| `candidate/grid-vote-component-stateless-46e78907` | `56af1fe6` | 1de7de28 | 〃 |
| `candidate/strategy-metadata-strict-46e78907` | `248e44a6` | 46e78907 | `D:/tmp/meta-46e78907` |

기존 개발 수용 후보는 dea4d141(backend)·cdd901f8(frontend)이다. 이번 두 제품 후보와 함께 Codex가 통합판을 고정해 전체 검증·jar/FE 빌드 각 1회로 묶는다.

## Codex 결정점

1. **R1**: 새 사본을 실행본으로 쓸지. 쓴다면 manifest를 재생성해야 한다.
2. **R2**: lease 최소안 수용 여부. 결정할 세부:
   - 인수 보류를 정지 없이 할지
   - 기동 후 대조 MISMATCH 때 자동 정지 여부
   - 갱신 실패 허용 횟수
   - TTL 90초
3. **R2 HISTORY_SQL**: NULL·목록 밖 상태를 미결로 세는 수정본 채택 여부와, 그 1회 시험 여부.
4. **R3**: 후보 배포 여부. 배포하면 지문 키 `composite.gridComponentLevelDedup` 추가로 **#203 지문도 바뀐다**(신호 불변). 94 재개는 이 판단 뒤다.
5. **후순위**: 기존 STRICT 세션 재시작 차단, PAPER 차단, MTF_MOMENTUM_CLOSED 목록 상태.

## 하지 않은 것·미확정

- 서버 systemd/linger/권한은 확인하지 않았다(미확정).
- 제품 lease 구현, 서비스 등록, 운영 HISTORY_SQL 실행은 하지 않았다.
- R3 영향 빈도는 합성 자료 기준이다. #94 실운영 빈도는 주장하지 않는다.
- 프런트 형 검사·시험은 node_modules가 없어 미실행이다.

`strategy_profitability_proven=false`. 체크섬: [SHA256SUMS](SHA256SUMS).
