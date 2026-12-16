공식 오프라인 연구 비교

| 연구 | 구간 | 판정 | 순수익 | 샤프 | MDD | 완료 거래 | PF | 스트레스 수익 | 스트레스 PF | 2022 MDD | 탈락 게이트 | Alpha #6 상관 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| alpha3_d1_donchian | Dev | DROP_DEV | 747.32% | 1.746 | 24.50% | 230 | 3.560 | 707.54% | 3.432 | 20.79% | mdd_2022 | 0.633 |
| alpha4_d1_tsmom | Dev | PASS_OPEN_HOLDOUT | 163.27% | 1.516 | 17.22% | — | — | 154.24% | — | 1.91% | 없음 | 0.581 |
| alpha4_d1_tsmom | Holdout | DROP_HOLDOUT | -2.37% | -0.026 | 20.31% | — | — | -3.92% | — | — | base_pf_and_return, base_sharpe, stress_sharpe_and_return, without_top_market | 0.424 |
| alpha5_d1_panic | Dev | DROP_DEV | -14.67% | -0.241 | 27.00% | 86 | 0.689 | -17.54% | 0.635 | 17.52% | base_mdd, base_net_pf, base_sharpe, stress_net_pf_and_return, without_top_market | 0.004 |
| alpha6_h4_trend | Dev | PASS_OPEN_HOLDOUT | 472.77% | 2.221 | 11.12% | 149 | 5.799 | 440.75% | 5.364 | 11.01% | 없음 | 1.000 |
| alpha6_h4_trend | Holdout | PASS_HOLDOUT | 33.76% | 1.037 | 14.47% | 64 | 1.859 | 30.15% | 1.744 | — | 없음 | 1.000 |
| alpha7_h4_rs | Dev | DROP_DEV | 522.89% | 2.129 | 19.51% | 374 | 1.997 | 409.75% | 1.815 | 16.41% | mdd_2022 | 0.621 |
| alpha8_h4_pullback | Dev | DROP_DEV | -8.57% | -0.260 | 14.52% | 210 | 0.880 | -15.06% | 0.786 | 3.63% | base_net_pf, base_sharpe, stress_net_pf_and_return, without_top_market | 0.201 |
| alpha9_h4_breadth | Dev | DROP_DEV | 622.34% | 2.175 | 17.26% | 162 | 4.223 | 584.19% | 3.998 | 15.85% | mdd_2022 | 0.569 |
| alpha10_h4_breadth_trail | Dev | PASS_OPEN_HOLDOUT | 1143.57% | 2.595 | 12.92% | 595 | 3.614 | 985.08% | 3.282 | 6.58% | 없음 | 0.713 |
| alpha10_h4_breadth_trail | Holdout | DROP_HOLDOUT | -1.59% | 0.042 | 26.98% | 358 | 0.978 | -10.25% | 0.863 | — | base_mdd, base_net_pf, base_sharpe, stress_net_pf_and_return, without_top_market | 0.745 |

누락 파일: 없음

상관계수는 구간별 공통 일별 수익률 30일 이상에서 계산합니다. 결측 날짜를 보간하지 않습니다.

