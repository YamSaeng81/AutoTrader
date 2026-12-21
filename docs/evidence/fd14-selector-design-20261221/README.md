# FD14 전략 선택형 LIVE 사전 설계 · 오프라인 Dev 비교 증적 (2026-12-21)

- **상태:** 사전 설계 및 오프라인 Dev 비교 완료(로컬 연구 전용, 운영 DB·매매 로직·Holdout 미접촉).
- **산출물:**
  - 설계서: [FD14_STRATEGY_SELECTOR_DESIGN_20261221.md](../../FD14_STRATEGY_SELECTOR_DESIGN_20261221.md)
  - 시뮬레이터: `scripts/fd14_selector_study/simulator.py`
  - Dev 비교 실행기: `scripts/fd14_selector_study/run_dev_study.py`
  - 회귀/불변식 테스트: `scripts/fd14_selector_study/test_simulator.py`
  - 실측 원문 JSON: [dev_simulation_results.json](dev_simulation_results.json)

## 검증 요약

- **pytest (`9/9 PASS`, 0.07s):**
  - `test_lookahead_free_regime_and_signals`: 미래 봉(`t+1` 이후) 극단 변조 시 시점 `t` 국면·신호 비트 일치
  - `test_intraday_stoploss_never_reenters_same_bar_open`: Codex 교차 감사 지적 반영 — `t+1` 장중 저가 손절 후 동일 `t+1` 시가 재진입 0건 증명
  - `test_unspecified_regime_blocks_new_entries`: 워밍업 미달 `UNSPECIFIED` 국면 신규 진입 100% 차단
  - `test_hold_existing_vs_force_rotate_cost_and_rotations`: 강제 교체 횟수 및 추가 전환 비용 실증
  - `test_higher_execution_cost_never_improves_final_equity_on_active_policy`: 비용 단조성 확인
  - `test_cooldown_suppresses_rapid_switches`: 전환 쿨다운 억제 확인
  - `test_holdout_path_blocked_by_default`: Holdout 캐시 접근 기본 차단 확인
  - `test_trend_or_cash_never_enters_mr_strategy`: `SELECTOR_TREND_OR_CASH` 정책의 MR 미진입 확인
  - `test_all_policies_run_cleanly_with_valid_bounds`: 7개 정책 전원 현금 음수·노출률 범위 위반 0건
- **Dev 4종목(BTC/ETH/SOL/XRP, H4, 2021~2024) 핵심 결론:**
  - `FORCE_ROTATE`는 강제 교체 244~248회로 수익률 급감(`907.8% → 506.8%`) → **설계에서 영구 배제**.
  - 약한 하위 전략(MR) 편입은 수익·샤프 희석 → **검증된 양의 기대값 전략만 편입**.
  - `SELECTOR_TREND_OR_CASH`가 20bps 스트레스 비용 기준 거래 수 -34%, 실행 비용 -38%, MDD -1.37%p 개선 및 최고 샤프(`1.430` vs 단일 추세 `1.427`) 달성.
- **남은 한계:**
  - 본 시뮬레이터는 4시간봉 OHLC 체결 근사이며 실제 호가창/부분체결/공유 자본 풀 경합은 반영하지 않는다.
  - 2025~2026 Holdout 데이터는 1월 사전등록 후 1회 개방을 위해 의도적으로 봉인 유지했다.
