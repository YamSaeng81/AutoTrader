# 2027년 1월 실거래 시험 매수 한도(`TrialCostCap`) 전환 절차서

> **코드 원천:** [TrialCostCap.java](../web-api/src/main/java/com/cryptoautotrader/api/service/TrialCostCap.java), [docker-compose.prod.yml](../docker-compose.prod.yml) (`L66-74`)  
> **현재 상태 (2026-12-28 08:09 KST):** 12월 누적 매수 원가+수수료 약 `37,644원` + 기존 선행 원가(`prior ≈ 9,954원`) ≈ **`47,598원 / 50,000원`** (잔여 약 `2,400원` — `DYNAMIC #96` 신규 매수가 `ENTRY_REJECTED`로 정상 보호 차단 중).

---

## 1. 반드시 지켜야 할 `TrialCostCap` 3대 코드 계약

1. **7개 키 전부 입력 또는 전부 공란 (Fail-Closed):**
   - `TRIAL_COST_CAP_TRIAL_ID`, `TRIAL_COST_CAP_CAP_KRW`, `TRIAL_COST_CAP_PRIOR_KRW`, `TRIAL_COST_CAP_EPOCH`, `TRIAL_COST_CAP_FEE_RATE`, `TRIAL_COST_CAP_MEMBERS`, `TRIAL_COST_CAP_NON_MEMBERS`
   - 하나라도 누락되거나 형식 오류면 **모든 실자금 매수 예약이 거절(`TRIAL_COST_CAP_INVALID`)** 된다 (매도·청산·정지는 정상 유지).
2. **`EPOCH` 함정 주의 (가장 중요한 주의사항):**
   - 코드 계약상 **모든 등록 회원(`MEMBERS`) 세션은 `EPOCH` 시각 이후에 생성된 것이어야 한다.**
   - 기존 세션(`LIVE #217`, `DYNAMIC #96` — 2026-12-18 생성)을 유지한 채 `TRIAL_COST_CAP_EPOCH`만 `2027-01-01T00:00:00+09:00`으로 올리면 **`TRIAL_COST_CAP_MEMBER_INVALID`로 모든 실자금 매수가 즉시 거절**된다!
3. **기동 시 1회 로드:**
   - `.env` 수정 후 `backend` 컨테이너만 재기동(`docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend`)해야 반영된다.
   - `docker-compose.prod.yml` 자체는 **1줄도 수정하지 않는다** (Compose SHA `0c098dbe…c5c8` 불변 유지).

---

## 2. 1월 전환 2가지 방안 비교

| 항목 | **방안 A (권장) — 기존 `#217`·`#96` 유지 + `CAP_KRW` 증액** | 방안 B — 새 세션 생성 + 1월 1일 `EPOCH` 리셋 |
|---|---|---|
| 대상 세션 | 기존 `LIVE #217` (`DAILY_SMA20`, 56일 ~`2027-02-12`) · `DYNAMIC #96` (`CMI_V2`) 그대로 유지 | 기존 `#96` 정지 후 1/1 신규 `DYNAMIC` 세션 생성 (`#217`은 별도 유지 시 `EPOCH`를 `#217` 이전으로 유지해야 함) |
| `.env` 변경 | **`TRIAL_COST_CAP_CAP_KRW` 1줄만 증액** (예: `50000` → `100000`, 즉 1월 신규 여력 `+50,000원`) | `TRIAL_ID`, `CAP_KRW`, `PRIOR_KRW=0`, `EPOCH`, `MEMBERS` 5줄 변경 + 새 세션 생성/시작 |
| 장점 | **`EPOCH` 불일치 위험 0**, `#217` 56일 연속성 보존, 작업 1분 완료 | 1월 장부·한도 숫자가 `0`부터 깔끔하게 시작 |
| 단점 | 누적 표시가 12월+1월 합산(`47,598 / 100,000원`)으로 보임 | 기존 `#217` 유지 시 결국 `EPOCH`를 1/1로 올릴 수 없음(`#217`까지 함께 교체해야 완전 리셋) |

### 방안 A 예시 (권장 · 1월 신규 매수 여력 +50,000원 부여 시)
- `TRIAL_COST_CAP_CAP_KRW=100000` (기존 `50000`에서 `+50,000원` 증액; 1월 추가 매수 상한을 10만원으로 원하면 `150000`)
- 나머지 6개 키(`TRIAL_ID`, `PRIOR_KRW`, `EPOCH`, `FEE_RATE`, `MEMBERS`, `NON_MEMBERS`)는 **그대로 유지**
- `12월 누적(~47,598원)`이 유지되므로 실제 1월 가용 신규 매수 한도는 약 `52,400원`이 됨

---

## 3. 안전한 적용 절차 (사용자 승인 후 실행, `backend` 단독 재기동)

### Step 1. 사전 안전 조건 확인 (열린 포지션 0 · 미결 주문 0)
- 웹 [아침 안전관제](/admin/briefing) 또는 `.\scripts\ops\verify_prod_health_readonly.ps1 -Hours 24` 실행해 `real_open_or_closing_pos = 0`, `active_or_unknown_orders = 0` 확인.

### Step 2. 서버 `.env` 백업 및 `TRIAL_COST_CAP_CAP_KRW` 수정 (운영 서버 SSH)
```bash
cd ~/crypto_trader/AutoTrader
cp -p .env ".env.bak-$(date +%Y%m%d_%H%M%S)"
# 현재 TrialCostCap 키 확인 (값 검토)
grep '^TRIAL_COST_CAP_' .env
# 예: 방안 A — CAP_KRW만 사용자 승인 금액(예: 100000)으로 수정 후 diff 확인
```

### Step 3. `backend` 단독 재기동 (`db`/`redis`/`frontend` 무중단)
```bash
docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend
# 기동 로그에서 '시험 누적 매수 원가 한도:' 정상 로드 및 configProblem 없음 확인
docker compose -f docker-compose.prod.yml logs --tail=80 backend | grep -E "시험 누적 매수 원가 한도|TRIAL_COST_CAP|Started"
```

### Step 4. 사후 검증 (웹 & 1-SSH 읽기 전용)
1. 웹 홈(`/`) 상단 **실거래 시험 매수 한도 게이지** 및 `/admin/briefing`에서 새 상한(`CAP_KRW`)·잔여액(`remainingBoundKrw`)·`configProblem=null`·`blockingProblem=null` 확인.
2. `.\scripts\ops\verify_prod_health_readonly.ps1 -Hours 24` 로 Compose SHA `0c098dbe…c5c8` 불변, `LIVE #217` · `DYNAMIC #96` `RUNNING`, `paper_running` 유지 확인.

### 롤백 방법 (문제 시 10초 복구)
```bash
cd ~/crypto_trader/AutoTrader
cp -p .env.bak-<타임스탬프> .env
docker compose -f docker-compose.prod.yml up -d --no-deps -t 90 backend
```
