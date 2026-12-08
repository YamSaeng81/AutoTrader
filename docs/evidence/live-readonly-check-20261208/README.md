# 운영 서버 읽기 전용 실조회 결과 (2026-12-08 15:25~15:32 KST)

> **실행 방식:** 사용자가 로컬 PC에서 `scripts/ops/live_readonly_inspect.py` (매 세션 ID/PW 직접 입력, 무저장, 읽기 전용 `READ ONLY` 트랜잭션 및 원격 조회 전용)를 직접 실행한 결과 기록이다.
> **운영 변경:** 0건 (조회 전용, 세션 기동/정지·배포·compose 수정 없음).

---

## 1. DB 읽기 전용 실조회 (2026-12-08 15:25:41 KST)

### 1-1. 핵심 상태 요약
| 항목 | 확인값 | 판정 |
|---|---|---|
| 조회 시각 (KST) | `2026-12-08 15:25:41` | — |
| Flyway 버전 | `V97` | 정상 (`581994e6` 배포 기준 일치) |
| 열린 포지션 (실자금) | `0` | 정상 |
| 미결 주문 (실자금) | `0` | 정상 |
| 정리 대기 (`cleanup_pending`) | `0` | 정상 |
| 정산 불일치 (`settlement_unresolved`) | `0` | 정상 |

### 1-2. 실자금 세션 현황 및 이상 발견 (`#203` 비상 정지)
| 구분 | 세션 ID | 상태 | 코인 | 가용 KRW | 투자비율 | 최근 24h 전략 로그 |
|---|---|---|---|---:|---:|---|
| `LIVE` | **#203** | **`EMERGENCY_STOPPED`** | `KRW-BTC` | `20,200.00` | `0.8000` | `HOLD` 11건, 마지막 `12-08 02:00 KST` |
| `DYNAMIC` | **#95** | **`RUNNING`** | 다중 (`CMI_V2`/H1) | `10,000.00` | `0.8000` | `HOLD` 151건, 마지막 `12-08 15:01 KST` |

**`#203` 비상 정지 타임라인 (`telegram_notification_log` 실조회):**
- `12-08 02:00 KST`: `#203` 마지막 정상 `HOLD` 평가.
- `12-08 02:10:12 KST` (발송 `02:10:15`): `EXCHANGE_DOWN` — `Upbit API 연속 3회 연결 실패` ("모든 실전매매 세션이 비상 정지됩니다").
- `12-08 02:10:12 KST` (발송 `02:10:15`): `SESSION_STOP` — `LIVE #203` (`KRW-BTC`, 총 자산 `20,200 KRW`, 수익률 `+0.00%`) 비상 정지.
- `12-08 02:12:42 KST`: `EXCHANGE_RECOVERED` — 2분 30초 만에 거래소 연결 복구. 그러나 `#203`은 자동 재개되지 않고 `EMERGENCY_STOPPED` 유지.
- **구조적 확인 필요 사항:** 텔레그램 경보는 모든 실전매매 세션 비상 정지를 안내했으나, `DYNAMIC #95`는 정지되지 않고 `RUNNING`을 유지함 (설계 의도 여부 및 재기동 절차 코드 감사 필요).

### 1-3. 검증 66세션 (`522~587`) 상태만 확인 (중간 성과 비열람 준수)
- `RUNNING`: **63**
- `STOPPED`: **3** (`576`, `577`, `578` — 상장폐지 `KRW-BLAST` 세션, 기존 확인과 동일)
- 수익률·잔고·거래 횟수 등 중간 성과 지표는 일절 조회·열람하지 않음.

### 1-4. DB 외부 접속 주체 확인 (`pg_stat_activity` · `INFRA_HARDENING_PLAN` §3-3)
| 접속 IP | 애플리케이션 | 연결 수 | 비고 |
|---|---|---:|---|
| `220.118.247.90` | `DBeaver 25.2.3` | 3 | 사용자 로컬 PC (유일한 외부 상시 주체) |
| `220.118.247.90` | 읽기 전용 점검 스크립트 | 1 | 조회 당시 임시 세션 (종료됨) |
| `172.22.0.8` | backend JDBC / `cat-single-instance` | 5 + 1 | 도커 내부망 |

→ 외부에서 `5432`로 직접 접속 중인 상시 주체는 사용자 PC의 DBeaver 1곳뿐임을 확인.

---

## 2. SSH 인프라 1단계 사전 점검 (`infra_preflight`, 2026-12-08 15:32 KST)

대상: `yhpapa.iptime.org:1822`, 경로 `~/crypto-auto-trader` (읽기 전용). 멈춤 조건 위반 **0건**.

### 2-1. P-1 · P-5 확인
- **P-1 (`docker-compose.prod.yml` SHA-256):**
  `338d8a1564f80eef85032d2af770615ba826b5aebf86acb2f267f956964c15bf`
  (서버 배포본 고유 해시. 저장소 compose로 덮어쓰기 절대 금지 — `INFRA_HARDENING_PLAN` §0)
- **P-5 (`backups/.last_success`):**
  `-rw-r--r-- 1 root root 21 Dec 8 09:14 backups/.last_success` (약 6시간 전 성공, 26시간 기준 통과)

### 2-2. P-2 포트 공개 현황
| 서비스 | 현재 바인딩 | 비고 |
|---|---|---|
| `backend` | `0.0.0.0:8080->8080/tcp`, `[::]:8080->8080/tcp` | 단계 C `127.0.0.1:8080` 축소 대상 |
| `db` | `0.0.0.0:5432->5432/tcp`, `[::]:5432->5432/tcp` | 단계 B 공유기 8432 차단 → 단계 C `127.0.0.1:5432` 축소 대상 |
| `db-backup` | `5432/tcp` | 내부망 전용 |
| `frontend` | `0.0.0.0:3000->3000/tcp`, `[::]:3000->3000/tcp` | 외부 UI |
| `grafana` | **`0.0.0.0:3001->3000/tcp`** | **추가 발견:** 계획서 초안(`127.0.0.1:3001`)과 달리 전체 개방 상태 → 단계 C 축소 대상에 포함 필요 |
| `prometheus` | `127.0.0.1:9091->9090/tcp` | 이미 루프백 한정 |
| `redis` | `6379/tcp` | 내부망 전용 |

### 2-3. §2-2 컨테이너 실제 이미지 `RepoDigests` (U-6 해소)
5개 컨테이너 모두 `RepoDigests`가 정상 채워져 있어 동일 바이트 고정이 가능함을 확인:

| 컨테이너 | 현재 태그 | `RepoDigest` |
|---|---|---|
| `/autotrader-db-1` | `timescale/timescaledb:latest-pg15` | `timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196` |
| `/autotrader-db-backup-1` | `timescale/timescaledb:latest-pg15` | `timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196` |
| `/autotrader-grafana-1` | `grafana/grafana:latest` | `grafana/grafana@sha256:83749231c3835e390a3144e5e940203e42b9589761f20ef3169c716e734ad505` |
| `/autotrader-prometheus-1` | `prom/prometheus:latest` | `prom/prometheus@sha256:5550dc63da361dc30f6fe02ac0e4dfc736ededfef3c8d12a634db04a67824d78` |
| `/autotrader-redis-1` | `redis:7-alpine` | `redis@sha256:8b81dd37ff027bec4e516d41acfbe9fe2460070dc6d4a4570a2ac5b9d59df065` |

---

## 3. 병렬 코드 감사 결과 (`581994e6` 배포본 기준 · Claude 읽기 전용 검증)

1. **`#203` `EMERGENCY_STOPPED` 유지 = 의도된 보호 동작 (재기동 불가):**
   - 운영 배포본 `581994e6`의 `LiveTradingService`는 `DAILY_SMA20`을 `LIMITED_TEST_STRATEGIES`로 지정해 `EXCHANGE_RECOVERED` 자동 재개(`:583-587`)와 수동 `POST /sessions/{id}/start`(`:538-544`, 409 거절)를 모두 차단한다(56일 기산점 `started_at` 덮어쓰기 방지, N01 수용).
   - **주의:** `nerite` 브랜치 HEAD에는 이 차단이 없으므로(`581994e6`과 `2eb42251`에서 분기) `nerite` 직접 배포 금지, DB `status` 수동 변경 금지.
   - **자본 배정 (`CapitalReservationService.java:76`):** 배정 점유 상태는 `RUNNING`, `PAUSED`, `CREATED` 3가지만 해당하므로 `EMERGENCY_STOPPED` 상태인 `#203`은 한도를 점유하지 않음(현재 `#95` 1만원만 점유). `createSession`은 동일 전략(`DAILY_SMA20`) 신규 생성 및 최초 1회 시작을 허용함.
2. **`DYNAMIC #95` `EXCHANGE_DOWN` 미정지 = 누락 버그 + 부수 효과:**
   - `LiveTradingService.onExchangeDown()`은 `live_trading_session`만 정지하며 `DynamicTradingService`에는 거래소 장애 리스너가 없다.
   - 단, `OrderExecutionEngine.cancelAllActiveOrders()`는 `session_kind` 구분 없이 활성 매수 주문을 취소하므로 장애 시 `#95`는 `RUNNING` 유지 상태에서 미체결 매수만 취소되는 중간 상태가 될 수 있다.
3. **`INFRA_HARDENING_PLAN` `U-4` · `U-9` 해소:**
   - **`U-4` 해소:** 프론트엔드(`src/lib/api.ts`, `/api/proxy`)는 브라우저에서 `:8080`을 직접 호출하지 않음(0건). 단계 C에서 `backend`를 `127.0.0.1:8080`으로 축소해도 웹 화면 무영향.
   - **`U-9` 해소:** `application-prod.yml` 부재, `application.yml` 기준 `/actuator/health`(`show-details: never`) · `/actuator/prometheus` 무인증 개방. 단계 C 적용 시 외부 노출 일괄 해소(내부 Prometheus 수집 무영향).

---

## 4. 후속 결정 대기 항목 (별도 운영 승인 필요)
1. **`LIVE #203` 처리 방향 (재기동 불가 확정):** (가) `#203`을 기록 그대로 종료할지, (나) `LIMITED_LIVE_TEST_PLAN` §5-8 F4·F5, §6-2 기준으로 신규 56일 제한시험 세션을 생성할지 결정 (`CapitalReservationService` 집계 규칙 확인 선행).
2. **`DYNAMIC #95` 유지/종료 여부:** 거래소 장애 자동 정지 누락 + `CMI_V2` 오프라인 기각(`EXIT_EXPERIMENT_REPORT_20261208.md`) 결과를 고려해 1만원 실거래 유지 여부 결정.
3. **인프라 정비 단계 A→B→C:** `U-4`·`U-9` 해소 완료. 단계 A(로컬 PC DBeaver SSH 터널 전환, 무중단) → 단계 B(공유기 8432 차단) → 단계 C(컨테이너 재생성: digest 고정 + `5432`/`8080`/`3001` `127.0.0.1` 축소, `#95` 임대/보유 공백 창에서만 실행).
