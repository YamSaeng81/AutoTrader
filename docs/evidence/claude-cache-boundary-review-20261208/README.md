# Claude 독립 검토 — 캐시 트랜잭션 경계 후보 d7e582c9

대상: `d7e582c991c93378849dfb1bf361334f157ffa9d` (부모 `581994e6`). 근거 지시: [CLAUDE_NEXT.md](../cache-isolation-fix-20261208/CLAUDE_NEXT.md).
정적 소스 대조만 했다. 빌드·전체 회귀·Docker·서버/운영 DB 접속 없음. 제품·Codex 후보·공유 문서 수정 없음.

## 1. 잠금·커넥션 경계 — 새 반례 없음

`market_data_cache`를 쓰는 곳은 `MarketDataUpsertService.upsert` 하나뿐이다(`git grep` 기준, JPA `save`/`delete`/`@Modifying` 없음. `DataController`의 삭제와 `DataCollectionService.saveAll`은 `candle_data` 테이블).

| upsert 호출부 | 바깥 트랜잭션 | 판정 |
|---|---|---|
| `MarketDataSyncService.syncPair` (`@Scheduled` 60초) | 없음(2026-09-28 제거) | REQUIRES_NEW = 단독 짧은 트랜잭션, 커넥션 1개 |
| `CandleGapBackfillService.backfillActivePairs` (`@Scheduled` 300초) | 없음 | 위와 같음 |
| `fetchWithCache` ← `DynamicTradingService.loadCandles` ← `processTick`(`@Transactional`) | 있음, NOT_SUPPORTED로 중단 | 아래 |

- **자기 잠금 대기:** 바깥 틱 트랜잭션이 캐시 행을 먼저 잠그려면 같은 트랜잭션에서 캐시 행을 써야 한다. 제품에는 그런 쓰기가 없으므로 "바깥이 잠근 행을 REQUIRES_NEW가 기다리는" 경로는 현재 불가능하다. `upsert` javadoc의 금지 조건은 향후 호출부 계약으로 유효하다.
- **다른 스레드와의 경합:** 동기화/백필과 틱 upsert가 같은 PK를 쓰면 독립 트랜잭션 간 일반 행 잠금 대기다. 두 쪽 모두 짧고 `lock_timeout 10s`가 상한이며, 실패는 캐시 트랜잭션만 롤백된다(Codex 경계 시험이 다룬 범위).
- **풀:** 커넥션을 중첩 획득하는 것은 DYNAMIC 틱 스레드 하나뿐이다(세션을 같은 스레드에서 순차 처리). 최대 바깥 1 + 캐시 1 = 2개(이전 1개). 스케줄러 풀 8, Hikari 최대 20. 중첩 획득 스레드가 하나라 서로 기다리는 풀 교착은 성립하지 않는다. 풀이 다른 이유로 고갈된 경우에만 캐시 획득이 `connection-timeout 30s` 후 예외가 되고, 그 예외는 캐시 실패로 격리된다(틱 지연 최대 30초는 잔여 관찰 항목).
- 이미 실행된 다섯 경계는 반복하지 않았다. 새 최소 재현은 반례가 없어 추가하지 않았다.

## 2. 마이그레이션

- `V97__evaluation_attempt.sql`: `581994e6..d7e582c9` 변경 없음(`git diff --stat` 공백). 새 파일은 `V98__market_data_cache_volume_capacity.sql` 하나.
- [public-xec-boundary.json](../cache-isolation-fix-20261208/public-xec-boundary.json) 초과 값 두 개:

| 값 | 정수부 | 소수부 | NUMERIC(20,8) | NUMERIC(38,8) |
|---|---|---|---|---|
| 1226285835404.17999030 | 13 | 8 | 초과(최대 12) | 수용, 반올림 없음 |
| 1210625001239.33347335 | 13 | 8 | 초과 | 수용, 반올림 없음 |

  스케일이 8로 같아 소수부 잘림이 없다. 엔티티 `precision=38, scale=8`도 일치.
- 기존 행·인덱스: 같은 스케일에서 정밀도만 늘리는 NUMERIC 변경은 PostgreSQL에서 테이블 재작성 없이 처리되나 실행 중 `ACCESS EXCLUSIVE` 잠금은 잡는다. 인덱스 `idx_market_data_cache_pair_tf_time`과 PK에 `volume`이 없어 재구축 대상이 아니다. Flyway는 PostgreSQL에서 마이그레이션별 트랜잭션이므로 실패하면 원상태가 유지된다. 이 항목은 문서 근거의 판단이며 Docker가 필요한 로컬 실측은 하지 않았다(잔여).

## 3. c9e4068c 체크섬 보충

원 [SHA256SUMS](../claude-cache-overflow-review-20261208/SHA256SUMS)는 작업 사본 기준이다. 이 PC는 `core.autocrlf=true`라 `residual-test.xml`, `tick-attribution.json`의 작업 사본은 CRLF이고 커밋 블롭은 LF다. 블롭 기준 목록은 [c9e4068c-SHA256SUMS-git-blob](c9e4068c-SHA256SUMS-git-blob)(`git show c9e4068c:<경로> | sha256sum`)이며, 두 파일만 다르고 LF 정규화 후 6/6 같다([claude-checksums.json](../cache-isolation-fix-20261208/claude-checksums.json)). 시험 실패나 수치 변경이 아니다. 원본 파일은 고치지 않았다.
