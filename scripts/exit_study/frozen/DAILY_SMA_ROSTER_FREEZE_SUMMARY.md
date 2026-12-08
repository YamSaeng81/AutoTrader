# `DAILY_SMA20` B1 23:00 UTC 마감봉 20일 창 결측 HOLD 사전 동결 요약

- 생성 시각(UTC): `2026-12-08T06:03:02Z`
- 기준 로스터 SHA-256: `9b9424864e9d589c36a94f87c7b852b312f4de23ef97c086ea8ef9d59c7cfec7`
- 필터 기준: 최근 `20`일 중 하루라도 `23:00 UTC` 마감봉 누락 시 강제 `HOLD` → 구간별 결측 HOLD 비율 **`≤ 10.0%`** 통과

## 요약 로스터
- **`Panel G_strict` (Dev):** `18 / 18종` 통과 (제외: `없음`)
- **`Panel G_strict` (Hold-out):** `14 / 21종` 통과 (제외: `KRW-WAXP, KRW-CVC, KRW-POWR, KRW-GLM, KRW-HIVE, KRW-PUNDIX, KRW-ELF`)
- **`Panel M_exBTC` (보조 3종):** `KRW-ETH, KRW-SOL, KRW-XRP`

## 코인별 결측 HOLD 일수 및 비율

| 코인 | 패널 | Dev 23:00 누락일 | Dev 결측 HOLD일 / 1,461일 (%) | Dev 통과 | Hold-out 23:00 누락일 | Hold-out 결측 HOLD일 / 340일 (%) | Hold-out 통과 |
|---|---|---:|---:|---|---:|---:|---|
| KRW-ANKR | G | 1 | 19 (1.30%) | PASS | 1 | 19 (5.59%) | PASS |
| KRW-BCH | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-BTC | M | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-CRO | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-CVC | G | 0 | 0 (0.00%) | PASS | 3 | 50 (14.71%) | EXCL(>10%) |
| KRW-DKA | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-ELF | G | 0 | 0 (0.00%) | PASS | 2 | 40 (11.76%) | EXCL(>10%) |
| KRW-ETH | M | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-G | G(HO) | 922 | 941 (64.41%) | EXCL(base) | 0 | 0 (0.00%) | PASS |
| KRW-GLM | G | 0 | 0 (0.00%) | PASS | 2 | 40 (11.76%) | EXCL(>10%) |
| KRW-HIVE | G | 0 | 0 (0.00%) | PASS | 4 | 52 (15.29%) | EXCL(>10%) |
| KRW-INJ | G(HO) | 1020 | 1039 (71.12%) | EXCL(base) | 0 | 0 (0.00%) | PASS |
| KRW-IOTA | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-JUP | G(HO) | 915 | 934 (63.93%) | EXCL(base) | 0 | 0 (0.00%) | PASS |
| KRW-NEAR | G | 0 | 2 (0.14%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-ONG | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-POLYX | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-POWR | G | 0 | 0 (0.00%) | PASS | 2 | 40 (11.76%) | EXCL(>10%) |
| KRW-PUNDIX | G | 0 | 0 (0.00%) | PASS | 4 | 61 (17.94%) | EXCL(>10%) |
| KRW-SC | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-SOL | M | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-T | G | 60 | 79 (5.41%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-WAVES | G | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
| KRW-WAXP | G | 0 | 0 (0.00%) | PASS | 2 | 40 (11.76%) | EXCL(>10%) |
| KRW-XRP | M | 0 | 0 (0.00%) | PASS | 0 | 0 (0.00%) | PASS |
