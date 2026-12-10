# 운영 기반 정비 절차 초안 — 이미지 버전 고정 · DB/백엔드 외부 노출 축소 (2026-12-08)

> **상태: 초안. 실행 승인 없음.** 로컬 읽기 전용으로 작성했다. 운영 서버 접속·설정 변경·배포·커밋은 하지 않았다.
> 아래 명령은 실행 후보이며, 실제 실행은 [현재 계획](LIMITED_LIVE_TEST_PLAN.md)의 승인 범위와 별도 승인을 따른다.

## 0. 근거와 범위

읽은 파일은 4개뿐이다(`docs/evidence/` 미열람). 기준 커밋은 작업 가지 `cbba056c`이다.

| 파일 | 확인한 사실 |
|---|---|
| `docker-compose.prod.yml` | `db`·`db-backup` = `timescale/timescaledb:latest-pg15`(3·90행), `prometheus` = `prom/prometheus:latest`(114행), `grafana` = `grafana/grafana:latest`(133행). `redis:7-alpine`(20행)도 부동 태그. 포트: `db` `"5432:5432"`(12행, 전체 개방), `backend` `"8080:8080"`(66행, 전체 개방), `frontend` `"3000:3000"`(87행), `prometheus` `127.0.0.1:9091`(125행), `grafana` 기본 `127.0.0.1:3001`(176행) |
| `.env.example` | Grafana 접속 방식 (A) SSH 터널 `ssh -L 3001:127.0.0.1:3001`(43–45행) 이 이미 기본으로 문서화됨. DB·백엔드 터널 안내는 없음 |
| `SecurityConfig.java` | `/api/v1/health`, `/api/v1/trading/health/exchange`, `/actuator/prometheus`, `/actuator/health` 를 `permitAll`(46–51행). 나머지는 `ApiTokenAuthFilter` 토큰 필요(60–62행) |
| `monitoring/prometheus.yml` | 수집 대상 `backend:8080` `/actuator/prometheus`(7–9행) — **도커 내부망** 주소 |

**배포본과 차이(중요).** 운영 배포 커밋 `581994e6`의 `docker-compose.prod.yml`은 이 가지와 다르다(`git diff 581994e6 HEAD`). 배포본에만 `JAVA_TOOL_OPTIONS`(평가 관문), `TRADING_TRIALCOSTCAP_*`, `TRADING_SUPERVISIONLEASE_*` 환경변수가 있고 `db-backup` 진입점도 옛 방식이다. 이미지 태그와 `ports`는 두 판이 같다.
→ **이 저장소의 compose 파일을 서버에 복사하면 안 된다.** 복사하면 누적 한도·감시 임대 설정이 빠져 꺼진다. 서버에 있는 파일을 그 자리에서 최소 수정한다.

## 1. 공통 변경 전 확인 항목

| # | 확인 | 명령(서버, 읽기 전용) | 멈춤 조건 |
|---|---|---|---|
| P-1 | 서버 compose 원본 보존·해시 | `cd <배포 경로>; sha256sum docker-compose.prod.yml; cp -p docker-compose.prod.yml docker-compose.prod.yml.bak-20261208` | 경로·해시가 배포 기록과 다르면 멈춤 |
| P-2 | 현재 포트 공개 상태 | `docker compose -f docker-compose.prod.yml ps --format 'table {{.Service}}\t{{.Ports}}'` 와 `ss -ltnp \| grep -E ':(5432\|8080\|3000\|3001\|9091)\b'` | 표와 다르면 멈춤 |
| P-3 | 운영 세션·보유·감시기 상태 | 현재 계획의 OPS 읽기 블록 | 감시 중(#95 임대 갱신 중)·미체결 주문·보유가 있으면 **컨테이너 재생성 단계는 보류** |
| P-4 | 외부에서 5432·8080 을 쓰는 주체 목록 | 아래 §3 U-1~U-4 | 목록을 닫기 전에는 외부 노출 축소 금지 |
| P-5 | 최근 백업 성공 | `ls -l backups/.last_success backups/ \| tail -3` | 26시간 초과면 백업 먼저 |

**컨테이너 재생성의 부작용(필수 인지).**
- `db` 재생성 = DB 재시작 → 백엔드 연결 일시 끊김.
- `backend` 재생성 = 백엔드 재기동 → 메모리 감시 임대(`SupervisionLease`)가 사라져 감시 대상 세션의 신규 매수가 막히고, 재개하려면 사람의 인수 절차가 필요하다(`docs/MONITOR_VS_JAVA_GUARD_AUDIT_20261208.md` §1). 외부 감시기가 백엔드를 못 보면 감시기 쪽 정지 판단도 함께 일어날 수 있다.
- 따라서 **재생성은 감시 세션 종료 후 또는 보유·미체결이 없는 창에서만** 한다. 백엔드 재기동은 기존 원칙대로 단계별 확인을 받는다.

## 2. 작업 1 — `latest` 태그를 명시 버전으로 고정

### 2-1. 원칙
- 1차 목표는 **"지금 돌고 있는 것과 정확히 같은 이미지"를 이름으로 고정**하는 것이다. 버전 올리기는 별도 작업으로 분리한다.
- 같은 이미지로 고정하면 재생성이 일어나도 실행 내용이 바뀌지 않는다. 태그와 함께 digest(`@sha256:`)까지 적으면 태그가 다시 밀려도 같은 바이트를 받는다.
- `db` 와 `db-backup` 은 같은 이미지·같은 태그로 묶어 고정한다(`pg_dump` 판이 서버보다 낮으면 백업 실패).

### 2-2. 현재 운영 버전 확인 명령(읽기 전용)

```bash
# (a) 컨테이너별 실제 이미지 ID 와 태그
docker compose -f docker-compose.prod.yml images
docker ps --format '{{.Names}}\t{{.Image}}\t{{.ID}}' | grep -E 'db|prometheus|grafana|redis'

# (b) 컨테이너가 실제로 쓰는 이미지 → 저장소 digest (고정에 쓸 값)
for c in $(docker compose -f docker-compose.prod.yml ps -q db db-backup prometheus grafana redis); do
  img=$(docker inspect --format '{{.Image}}' "$c")
  echo "== $(docker inspect --format '{{.Name}} {{.Config.Image}}' "$c")"
  docker image inspect --format 'id={{.Id}} digests={{json .RepoDigests}} created={{.Created}}' "$img"
  docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$img"
done

# (c) 프로그램이 스스로 말하는 버전
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -Atc \
  "select version(); select extversion from pg_extension where extname='timescaledb';"
docker compose -f docker-compose.prod.yml exec -T db-backup pg_dump --version
docker compose -f docker-compose.prod.yml exec -T prometheus prometheus --version
docker compose -f docker-compose.prod.yml exec -T grafana grafana server -v || \
docker compose -f docker-compose.prod.yml exec -T grafana grafana-server -v
docker compose -f docker-compose.prod.yml exec -T redis redis-server --version
```

**판독 주의.**
- `latest` 태그가 로컬에 이미 "더 새 이미지"를 가리키고 있을 수 있다(누군가 `pull` 만 하고 재생성 안 함). 반드시 **컨테이너가 쓰는 이미지 ID**(b)에서 digest 를 얻는다. `docker image ls` 의 태그로 판단하지 않는다.
- 이 서버 도커는 containerd 저장소라 `.Image`가 config ID가 아니라 manifest/index digest 일 수 있다. `RepoDigests`가 비어 있으면 고정 값을 확정하지 말고 멈춘다(U-6).
- TimescaleDB 는 **이미지 태그 버전 ≥ DB 안의 확장 버전(`extversion`)** 이어야 한다. 낮은 판으로 고정하면 DB가 확장을 못 읽고 기동 실패할 수 있다. PostgreSQL 메이저(15)는 절대 바꾸지 않는다.

### 2-3. 단계별 실행 순서
1. §1 P-1~P-5 완료.
2. §2-2 결과를 표로 기록: 서비스 / 현재 태그 / 컨테이너 이미지 ID / RepoDigest / 프로그램 버전.
3. 서버 compose 에서 `image:` 4곳(+선택 `redis`)만 수정. 예:
   `timescale/timescaledb:<확인한 판>-pg15@sha256:<RepoDigest>` — `<…>` 는 2단계 실측값으로만 채운다. 추정 금지.
4. 문법·차이 확인(컨테이너 변화 없음): `docker compose -f docker-compose.prod.yml config --quiet && diff docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml` — `image:` 줄 외 변경이 있으면 멈춤.
5. 재생성 없이 확인: `docker compose -f docker-compose.prod.yml pull --dry-run` 이 지원되지 않으면 `docker image inspect <고정값>` 로 로컬 존재만 확인. **이미지 ID가 현재 컨테이너와 같으면** 고정은 실행 내용 변화가 없다.
6. 적용은 낮은 위험 순: `prometheus` → `grafana` → `db-backup` → `db`. 각각 `docker compose -f docker-compose.prod.yml up -d --no-deps <서비스>` 후 상태·로그 확인. `db` 는 §1 부작용 창에서만.
7. 이미지 ID가 같으면 compose 가 "up-to-date"로 재생성하지 않을 수도 있다. 이 경우 다음 정기 재기동 때 반영되며 따로 강제하지 않는다.

### 2-4. 롤백
- 같은 이미지로 고정했으므로 롤백 대상은 compose 파일뿐이다: `cp -p docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml` 후 해당 서비스 `up -d --no-deps`.
- Grafana 는 상위 판으로 한 번 기동되면 `grafana_data` DB 구조가 올라가 **하위 판 복귀가 안 될 수 있다.** 판 올리기를 섞지 않는 이유다. 올리기를 한다면 사전에 `grafana_data`·`prometheus_data` 볼륨을 별도 백업한다.
- TimescaleDB 판 올리기 시 `ALTER EXTENSION timescaledb UPDATE` 이후에는 하위 이미지로 되돌릴 수 없다. 이번 작업 범위 밖이다.

## 3. 작업 2 — SSH 터널 전환 후 5432·8080 외부 노출 축소

### 3-1. 현재 구조(설정 파일 기준)
- `db` 는 `"5432:5432"` 로 모든 인터페이스에 열려 있다. 외부 접속 `yhpapa.iptime.org:8432` 는 공유기 포트포워딩 8432→서버 5432 로 보인다(공유기 설정은 미확인, U-1).
- `backend` 8080 도 모든 인터페이스에 열려 있고, `/actuator/prometheus`·`/actuator/health`·`/api/v1/health`·`/api/v1/trading/health/exchange` 는 무인증이다.
- 내부 사용자는 포트 공개가 필요 없다: `backend`→`db:5432`(41행), `db-backup`→`db`, `prometheus`→`backend:8080`(prometheus.yml 9행), `frontend`→`http://backend:8080`(82행). 모두 도커 내부망 이름을 쓴다.
- **도커가 공개한 포트는 호스트 방화벽(ufw 등) 규칙을 우회한다.** 그래서 노출 축소는 방화벽이 아니라 compose 의 `ports` 를 `127.0.0.1:` 바인딩으로 바꾸는 것이 본 수단이다.

### 3-2. 외부 사용 주체 목록(전환 전 반드시 닫을 것)

| # | 주체 | 쓰는 포트 | 전환 방법 |
|---|---|---|---|
| U-1 | 사람의 DB 조회(로컬 PC → iptime 8432) | 5432 | SSH 터널 `-L 15432:127.0.0.1:5432` |
| U-2 | 외부 Python 감시기(`pair_monitor`·`cont_monitor`·`lease_keeper` 등)의 DB 읽기 | 5432 | 감시기 실행 PC에서 같은 터널 + 접속 주소 변경. **감시 운영 중에는 바꾸지 않는다** |
| U-3 | 외부 감시기·운영 스크립트의 백엔드 API 호출(임대 갱신·정지 API 등) | 8080 | SSH 터널 `-L 18080:127.0.0.1:8080`. 접속 주소가 어디에 박혀 있는지 미확인 |
| U-4 | 브라우저가 8080 을 직접 부르는지 | 8080 | CORS 에 `http://${HOST_IP}:3000` 등이 있어(44행) 직접 호출 흔적일 수 있음. 프론트가 `INTERNAL_BACKEND_URL` 로만 중계하는지 미확인 |
| U-5 | 외부 상태 감시(업타임 점검 등)가 `/actuator/health`·`/api/v1/health` 를 부르는지 | 8080 | 있으면 터널 또는 frontend 경유 경로로 이전 |

> U-2·U-3 이 끊기면: 임대 갱신이 멈춰 #95 신규 매수가 막히고, 감시기가 백엔드를 못 보는 상태가 된다. 감시기의 정지·청산 경로도 백엔드 API 라 함께 막힌다. **가장 위험한 실패**이므로 감시 세션이 돌고 있는 동안에는 단계 B 이후를 하지 않는다.

### 3-3. 단계별 실행 순서

**단계 A — 터널을 "추가"하고 검증(아무것도 끊지 않음).** 서버 변경 없음.
1. SSH 접속 경로 확인: 로컬 PC에서 `ssh -o BatchMode=yes <user>@<host> 'echo ok; ss -ltn | grep -E ":(5432|8080)\b"'`. SSH 포트·계정·키는 미확인(U-7). 키 인증이 안 되면 멈춤.
2. 터널 열기(로컬 PC):
   `ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 15432:127.0.0.1:5432 -L 18080:127.0.0.1:8080 <user>@<host>`
3. DB 검증(읽기): `psql "host=127.0.0.1 port=15432 dbname=crypto_auto_trader user=trader" -Atc "select now(), current_user;"` — 비밀번호는 매번 요청받는다.
4. 같은 질의를 기존 경로 `host=yhpapa.iptime.org port=8432` 로도 실행해 **두 경로가 같은 DB** 인지 확인(`select system_identifier from pg_control_system();`, 두 값 동일).
5. 백엔드 검증: `curl -fsS http://127.0.0.1:18080/actuator/health` 와 토큰 필요한 읽기 API 1개.
6. 감시기가 돌지 않는 시간에 감시기 설정을 터널 주소로 바꾼 사본으로 읽기 전용 점검만 실행(U-2·U-3). 터널을 상시 유지하려면 `autossh` 또는 Windows 작업 스케줄러 재시작 구성이 필요하다(별도 결정).
7. **며칠 병행 운용**: 모든 주체가 터널로 붙는지 서버에서 확인. 외부 출발 연결이 남았는지 본다:
   `docker compose exec -T db psql -U trader -d crypto_auto_trader -Atc "select client_addr, application_name, count(*) from pg_stat_activity where client_addr is not null group by 1,2;"`
   터널 경유는 도커 게이트웨이(예: `172.x.0.1`)로, 공유기 경유는 공유기/외부 주소로 보인다. 외부 주소가 0 이 될 때까지 단계 B 금지.

**단계 B — 공유기 포트포워딩 8432 해제(compose 변경 없음, 재기동 없음).**
8. 공유기에서 8432→5432 규칙만 끈다. 서버 컨테이너는 손대지 않는다.
9. 검증: 외부에서 `nc -vz yhpapa.iptime.org 8432` 실패, 터널 `psql` 성공, 백엔드·백업 정상.
   이 단계는 공유기 규칙만 되살리면 즉시 원복되므로 첫 차단 단계로 가장 안전하다.

**단계 C — compose 바인딩을 127.0.0.1 로 축소(재생성 필요, §1 부작용 창에서만).**
10. 서버 compose 최소 수정:
    `db.ports: "127.0.0.1:5432:5432"`, `backend.ports: "127.0.0.1:8080:8080"`. 다른 줄은 손대지 않는다(배포본 환경변수 보존).
11. `docker compose -f docker-compose.prod.yml config --quiet` 와 백업본 `diff` — `ports` 두 줄 외 변경이면 멈춤.
12. `db` 먼저: `docker compose -f docker-compose.prod.yml up -d --no-deps db` → healthy 확인 → 백엔드 로그에 DB 재연결 확인.
13. `backend`: 백엔드 재기동 절차(단계별 확인)에 따라 `up -d --no-deps backend`. **`--build` 금지** — 이 compose 는 `build:` 만 있어 다시 빌드하면 배포 이미지가 바뀔 수 있다. 기존 이미지 재사용 여부를 미리 확인(U-8).
14. 검증: 서버에서 `ss -ltn` 에 `127.0.0.1:5432`·`127.0.0.1:8080` 만 보임. 외부에서 `<서버IP>:5432`·`:8080` 실패. 터널 경유 DB·API 성공. Prometheus 대상 상태 정상(`curl -s 127.0.0.1:9091/api/v1/targets` 의 `health":"up"`). 프론트 화면 정상(U-4 확인 결과 반영). Grafana 패널 수집 지속.

**단계 D — 무인증 actuator 정리(선택, 코드 변경 필요하므로 이번 범위 밖).**
- 단계 C 후에는 8080 이 외부에 없으므로 `/actuator/prometheus`·`/actuator/health` 무인증은 서버 내부·도커망에만 남는다. 이것만으로 외부 노출 문제는 해소된다.
- 추가로 줄이려면 후보: `management.server.port` 를 별도 포트로 분리해 도커 내부망에만 두기, 또는 `/actuator/health` 의 상세 정보 표시 끄기. `application-prod` 설정은 읽지 않았다(U-9). 코드·설정 변경은 별도 승인 작업으로 둔다.
- 3000(frontend)도 `"3000:3000"` 전체 개방이다. 이번 요청 범위 밖이지만 같은 방식으로 볼 대상이다.

### 3-4. 접속 끊김 시 즉시 복구(롤백)

| 증상 | 즉시 조치 | 확인 |
|---|---|---|
| 단계 A 터널이 안 붙음 | 기존 iptime 8432 경로 그대로 사용(아무것도 바꾸지 않았으므로 원복 불필요) | — |
| 단계 B 후 누락된 외부 주체 발견 | 공유기 8432→5432 규칙 다시 켜기 | 외부 `nc -vz … 8432` 성공 |
| 단계 C 후 감시기·스크립트가 API/DB 를 못 봄 | 서버에서 `cp -p docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml` → `up -d --no-deps db` / `backend` | `ss -ltn` 에 `0.0.0.0:5432`·`:8080` 복귀 |
| 단계 C 후 SSH 자체가 안 됨 | compose 변경은 SSH 와 무관하다. 서버 콘솔·Cockpit(호스트 9090) 으로 들어가 위 원복 실행 | — |
| 백엔드 재기동 후 #95 매수 막힘 | 정상 동작(임대 소실). 기존 인수·전환 절차로 재개 — 이 문서 범위 밖 | 감시 문서 절차 |
| DB 재시작 후 백엔드 연결 오류 지속 | `docker compose logs --tail 200 backend` 확인 후 백엔드 재기동은 단계별 확인을 받아 진행 | `/actuator/health` UP |

복구 원칙: **원복은 백업한 서버 compose 파일 복사 한 가지로만** 한다. 저장소 compose 를 가져다 쓰지 않는다(§0).

## 4. 미확인 항목

| # | 항목 | 왜 중요한가 | 어디서 확인 |
|---|---|---|---|
| U-1 | 공유기 8432→5432 포트포워딩 실제 규칙과 다른 포워딩(8080·3000·22) | 단계 B 대상·원복 방법 | 공유기 관리 화면 |
| U-2 | 감시기·스크립트의 DB 접속 주소 위치 | 단계 A-6 | 감시기 실행 PC 설정(이번 범위 밖) |
| U-3 | 감시기·스크립트의 백엔드 API 주소(8080 직접인지, 도메인인지) | 임대 갱신 끊김 위험 | 같은 곳 |
| U-4 | 프론트가 브라우저에서 8080 을 직접 부르는지 | 단계 C 후 화면 장애 | 프론트 코드(이번에 읽지 않음) |
| U-5 | 외부 업타임 점검 존재 여부 | 단계 C 후 오경보 | 운영자 확인 |
| U-6 | containerd 저장소에서 `RepoDigests` 가 채워지는지 | 고정 값 확정 | §2-2 (b) 실행 결과 |
| U-7 | SSH 포트·계정·키 인증, 공유기 22 포워딩 | 터널 전제 | 운영자 확인 |
| U-8 | 서버의 backend 이미지 이름·태그와 `up` 시 재빌드 여부 | 단계 C-13 에서 배포 이미지 변경 위험 | `docker compose images backend`, 배포 기록 |
| U-9 | `application-prod` 의 `management.*` 설정(노출 엔드포인트·health 상세) | 단계 D 판단 | 설정 파일(이번에 읽지 않음) |
| U-10 | 서버 compose 파일이 정말 `581994e6` 판과 같은지 | 최소 수정 대상 | §1 P-1 해시 |
| U-11 | 각 이미지의 실제 운영 버전 | 작업 1 전체 | §2-2 실행 결과 |

---

## 5. 1단계 실측 결과 기록 (2026-12-08 15:25~15:32 KST, 읽기 전용)

> 상세 원문은 [live-readonly-check-20261208/README.md](evidence/live-readonly-check-20261208/README.md) 참조. 서버 변경 0건, 멈춤 조건 위반 0건.

- **P-1 (서버 `docker-compose.prod.yml` SHA-256):** `338d8a1564f80eef85032d2af770615ba826b5aebf86acb2f267f956964c15bf` (저장소 compose 덮어쓰기 금지 재확인).
- **P-5 (최근 백업):** `Dec 8 09:14 backups/.last_success` (26시간 기준 통과).
- **P-2 (포트 공개 현황):** `backend` `0.0.0.0:8080`, `db` `0.0.0.0:5432`, `frontend` `0.0.0.0:3000`, **`grafana` `0.0.0.0:3001` (추가 발견 — 초안의 `127.0.0.1:3001`과 상이하므로 단계 C 축소 대상에 포함 필요)**, `prometheus` `127.0.0.1:9091`, `redis` 내부망 전용.
- **§3-3 (`pg_stat_activity`):** 외부 `5432` 상시 접속 주체는 사용자 PC(`220.118.247.90`, `DBeaver 25.2.3`) 1곳뿐임을 확인.
- **§2-2 (`RepoDigests` — U-6 해소):**
  - `db` · `db-backup`: `timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196`
  - `grafana`: `grafana/grafana@sha256:83749231c3835e390a3144e5e940203e42b9589761f20ef3169c716e734ad505`
  - `prometheus`: `prom/prometheus@sha256:5550dc63da361dc30f6fe02ac0e4dfc736ededfef3c8d12a634db04a67824d78`
  - `redis`: `redis@sha256:8b81dd37ff027bec4e516d41acfbe9fe2460070dc6d4a4570a2ac5b9d59df065`
- **코드 감사 해소 (`581994e6` 기준 · Claude 읽기 전용 검증):**
  - **`U-4` 해소:** 브라우저는 `:8080`을 직접 호출하지 않음(Next.js `/api/proxy` → 내부망 `http://backend:8080` 중계, `ws://`/`:8080` 직접 호출 0건). 단계 C `127.0.0.1:8080` 축소 시 웹 화면 무영향.
  - **`U-9` 해소:** `application-prod.yml` 없음. `application.yml` 기준 `/actuator/health`(`show-details: never`) · `/actuator/prometheus` 무인증 개방 → 단계 C `127.0.0.1:8080` 적용 시 외부 노출 일괄 해소(내부 Prometheus 수집 무영향).
  - **`U-8` 및 66개 Paper 세션(`522~587`) 재기동 안전 확인 해소:** `backend` 재기동 시 약 35초 후 DB의 `RUNNING` Paper 세션이 자동 재개(포지션·잔액 손실 없음; 재기동 시각만 검증 근거에 기록 권고). `up -d --no-deps --no-build backend`는 기존 로컬 `<project>-backend` 이미지를 재사용하며, 실행 전 `docker compose -f docker-compose.prod.yml images backend`로 태그 존재만 확인.
- **남은 선행 확인:** `U-1`(공유기 8432 해제)만 사용자 직접 처리. 단계 C는 `#95` 종료 후 바로 실행 가능.

---

## 6. 단계 A → B → C 확정 실행 절차서 (2026-12-08 실측값 반영)

> **선행 조건:** `#203` 기록 보존 종료(`EMERGENCY_STOPPED`), `#95` 종료(`STOP`), 실거래 보유·미결 0 확인 후 진행.

### 단계 A — 로컬 PC SSH 터널 검증 (무중단, 서버 변경 0건)
```powershell
# 1) 로컬 PC PowerShell (DB 15432 · Backend 18080 · Grafana 13001 동시 터널)
ssh -N -p 1822 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 `
  -L 15432:127.0.0.1:5432 -L 18080:127.0.0.1:8080 -L 13001:127.0.0.1:3001 `
  manicstr@yhpapa.iptime.org

# 2) 새 PowerShell 창에서 백엔드 헬스 확인 ({"status":"UP"} 반환이 정상)
curl.exe -fsS http://127.0.0.1:18080/actuator/health
```
- DBeaver 접속 대상을 `127.0.0.1:15432`로 전환 테스트 후 기존 `8432` 연결 종료.

### 단계 B — 공유기 `8432 → 5432` 포트포워딩 해제 (무중단, 즉시 원복 가능)
- 공유기 관리 화면에서 `8432 → 5432` 규칙 비활성화 (8080 포워딩이 있다면 함께 비활성화).
- 터널 경유 DB 조회 및 웹 화면(`:3000`) 정상 확인.

### 단계 C — 서버 `docker-compose.prod.yml` 최소 수정 (백업 → digest 고정 + 포트 축소 → 검증)
**절대 규칙:** 저장소 `docker-compose.prod.yml`로 덮어쓰기 금지, `--build` 금지. 서버 원본(`SHA-256: 338d8a15…15bf`)에서 `image:` 5줄과 `ports:` 3줄만 최소 수정한다.

```bash
# 1) 서버 SSH 접속 후 원본 해시 검증 및 백업
cd ~/crypto_trader/AutoTrader
sha256sum docker-compose.prod.yml
# 기대값: 338d8a1564f80eef85032d2af770615ba826b5aebf86acb2f267f956964c15bf
cp -p docker-compose.prod.yml docker-compose.prod.yml.bak-20261208

# 2) 수정 대상 (실측 RepoDigests 5종 + ports 3곳)
#   db / db-backup image: timescale/timescaledb@sha256:b26180320dea45a27190318903f63cc2839f190315663a53b6429a937dd02196
#   grafana        image: grafana/grafana@sha256:83749231c3835e390a3144e5e940203e42b9589761f20ef3169c716e734ad505
#   prometheus     image: prom/prometheus@sha256:5550dc63da361dc30f6fe02ac0e4dfc736ededfef3c8d12a634db04a67824d78
#   redis          image: redis@sha256:8b81dd37ff027bec4e516d41acfbe9fe2460070dc6d4a4570a2ac5b9d59df065
#   db.ports:      "127.0.0.1:5432:5432"
#   backend.ports: "127.0.0.1:8080:8080"
#   grafana.ports: "127.0.0.1:3001:3000"

# 3) 문법 및 변경 범위 검증 (image 5줄 + ports 3줄 외 변경 있으면 멈춤)
docker compose -f docker-compose.prod.yml config --quiet
diff -u docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml

# 4) 저위험 순 적용 (--no-deps, --build 절대 금지 · backend 기존 이미지 태그 사전 확인)
docker compose -f docker-compose.prod.yml images backend
docker compose -f docker-compose.prod.yml up -d --no-deps prometheus
docker compose -f docker-compose.prod.yml up -d --no-deps grafana
docker compose -f docker-compose.prod.yml up -d --no-deps db-backup
docker compose -f docker-compose.prod.yml up -d --no-deps redis
docker compose -f docker-compose.prod.yml up -d --no-deps db
docker compose -f docker-compose.prod.yml up -d --no-deps --no-build backend
# (참고: backend 재기동 시각(KST)을 66개 Paper 세션 검증 근거용으로 메모해 둔다)

# 5) 최종 검증
docker compose -f docker-compose.prod.yml ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
curl -fsS http://127.0.0.1:8080/actuator/health
curl -fsS http://127.0.0.1:9091/api/v1/targets | grep -o '"health":"[^"]*"'
```

### 즉시 롤백 명령 (이상 시)
```bash
cd ~/crypto_trader/AutoTrader
cp -p docker-compose.prod.yml.bak-20261208 docker-compose.prod.yml
docker compose -f docker-compose.prod.yml up -d --no-deps --no-build db backend grafana prometheus db-backup redis
```

---

## 7. 단계 C 적용 완료 기록 (2026-12-10 14:17:39 KST)

- **실행 도구:** `scripts/ops/apply_infra_stage_c.ps1` (사전 안전 검사 `RUNNING_LIVE=0, RUNNING_DYN_REAL=0, OPEN_POS=0` 통과 후 적용)
- **원본 백업:** `~/crypto_trader/AutoTrader/docker-compose.prod.yml.bak-20261208` (`SHA-256: 338d8a15…15bf`)
- **적용 후 `docker-compose.prod.yml` SHA-256:** `55f5059421341182b3c73d7ee9ac366102b89379f29f50eb143e6db1f2920cb0`
- **적용 내용:** 5개 이미지 `RepoDigests` 고정 (`db`, `db-backup`, `grafana`, `prometheus`, `redis`) + 3개 포트 루프백 축소 (`backend 127.0.0.1:8080`, `db 127.0.0.1:5432`, `grafana 127.0.0.1:3001`), `--no-build` 기존 `backend` 이미지 유지.
- **`backend` 재기동 시각 (66개 Paper 세션 `522~587` 검증 근거 구분 시점):** **`2026-12-10 14:17:39 KST`**
- **최종 상태:** 전 서비스 `Up` (`db`·`redis` `healthy`, `frontend` 무중단), `http://127.0.0.1:8080/actuator/health` = `{"status":"UP"}`. (직후 Prometheus 타겟은 스크랩 주기 전이라 일시 `down` 표기 → 다음 주기 자동 `up` 확인 권장.)
