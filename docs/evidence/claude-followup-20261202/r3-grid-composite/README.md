# R3 — GRID 투표 상태의 CMI_V2 최종 신호 영향과 최소 보완 후보

지시: [후속 지시 R3](../../review-claude-overnight-20261202/CLAUDE.md). 운영 0. 전체 31전략 재시험·실거래·#94 설정 변경 없음.

| 가지 | SHA | 내용 |
|---|---|---|
| `test/grid-composite-impact-7ec8ec6c` | `1de7de28` | 46e78907 동작 재현 시험(제품 변경 0). 7ec8ec6c 위 |
| `candidate/grid-vote-component-stateless-46e78907` | `56af1fe6` | 최소 보완 후보 + 시험 갱신. 1de7de28 위 |

작업 사본은 `D:/tmp/strat-46e78907`이다. 원격에 push하지 않았다.

## 1. 실제 복합 경로 재현 (1de7de28, 46e78907 동작)

**시험 대상**: `CompositePresets.factories().get("COMPOSITE_MOMENTUM_ICHIMOKU_V2")`가 만드는 실제 기본 프리셋.

- 구성: Ichimoku 필터 → Composite[MACD .5, SUPERTREND .3, GRID .2], EMA 필터 ON.
- **필터를 끄거나 성분을 대역으로 바꾸지 않았다.**

**파라미터**: DYNAMIC 엔진이 risk_config 값이 NULL일 때 넘기는 기본값이다(`DynamicTradingService.java:245-247,1116-1124`).

- weak .20, strong .40, emaFilterDampenFactor .7, coinPair·timeframe=H1.
- 엔진은 #94 strategy_params(maxOrderKrw·excludeCoins)를 지우고 넘긴다.

**봉 자료**: 고정 시드 합성 H1 320봉.

- 40봉마다 하락·반등·횡보 국면을 바꾼다.
- 봉120부터 닫힌 봉마다 1회, 최대 500봉 창(`CANDLE_LOOKBACK`)을 넘긴다.

**비교하는 인스턴스 넷**:

| 인스턴스 | 뜻 |
|---|---|
| 지속 | 운영 (세션, 코인) 인스턴스 |
| 재기동 | 그 봉에서 새 인스턴스 |
| 이력 재생 | 새 인스턴스에 같은 과거 창을 다시 먹임 |
| 보유0 기준 | 모든 BUY가 가드에 막혀 보유가 한 번도 없는 순서. 이때만 `levelDedupEnabled=false` 결과와 같다 |

**200시드 조사 결과** ([r3-probe-46e78907-behavior.tsv](runs/r3-probe-46e78907-behavior.tsv)):

| 항목 | 값 |
|---|---|
| 평가 수 | 40,000 |
| 지속 ≠ 재기동 최종 신호 | **27건 (0.07%)**, 모두 지속 HOLD / 재기동 BUY |
| 행동 같고 점수만 다른 경우 | 0 |
| 재기동 BUY 강도 | 20.3~23.1 (weak 임계 .20 바로 위 — GRID .2 기여가 최종 BUY를 만든 경우) |
| 레벨을 잡은 투표 시점의 최종 신호 | **HOLD 24건**(매수 시도 자체 없음), BUY 3건 |

**고정 사례** ([TEST-…-46e78907-behavior.xml](runs/TEST-CmiV2GridCompositeImpactTest-46e78907-behavior.xml), 5/5):

**시드17 — 매수 시도 없는 투표가 다음 BUY를 지움**

- 봉300: GRID가 BUY를 투표했지만 최종 신호는 HOLD다. 그래도 레벨을 잡는다.
- 봉307: 같은 닫힌 봉 창인데 결과가 갈린다.

| 인스턴스 | 봉307 최종 신호 |
|---|---|
| 지속 | HOLD(강도 0) |
| 재기동 | BUY(20.34) |
| 봉303 세션 정지·재시작 | BUY |
| 같은 이력 재생 | HOLD(= 지속) |
| 보유0 기준 | BUY |

**시드152 — 정상 외부 가드로 미체결된 뒤 다음 봉**

- 봉303: 최종 BUY. 가드가 막으면 보유 0으로 남는다.
- 봉304: 지속 HOLD(DEDUP). 보유0 기준과 재기동은 BUY다.
- 실제로 체결됐다면 엔진은 보유 중 같은 코인을 재매수하지 않는다. 그래서 다음 봉 HOLD는 결과상 무해하다. 이 사례는 미체결 순서만 본다.

**정정**: 이전 검토([strategy-review §3-2](../../strategy-review-20261201/README.md))는 "세션 정지·재시작 사이에 GRID 상태가 이어진다"고 썼다. 이는 틀렸다.

- `stopSession`·`emergencyStop`·`deleteSession`이 `clearSessionState`로 (세션, 코인) 인스턴스를 지운다(46e78907 `DynamicTradingService.java:698,754,785,3834`).
- 따라서 상태가 사라지는 경우는 **backend 재기동과 세션 정지·재시작 모두**다.

**재현의 범위**:

- 실제 기본 프리셋·엔진 기본 파라미터의 합성 봉이다.
- 운영 risk_config 실제 값·레짐별 가중치(DB)·실제 시세·#94 실제 이력이 아니다.
- 따라서 "#94 실운영에서 몇 번 바뀌었다"를 주장하지 않는다. 0.07%는 이 합성 자료의 빈도일 뿐이다.

## 2. 최소 보완 후보 (56af1fe6)

복합 투표용 GRID 성분만 레벨 상태를 갖지 않게 했다. **단독 GRID의 의도된 dedup은 그대로다.**

| 변경 | 내용 |
|---|---|
| `GridStrategy.voteComponent()` | 새 정적 생성. `levelDedupEnabled` 기본값만 false. 명시 파라미터는 그대로 따른다 |
| `GridStrategy()` | 그대로(기본 true). `StrategyRegistry`의 단독 GRID(`GridStrategy::new`)는 불변 |
| 생성 지점 3곳 | `CompositePresets.momentumCore`·`momentumV2Core`, `CompositeRegimeRouter` |
| 규칙 지문 | `composite.gridComponentLevelDedup=false`(`CompositePresets.GRID_COMPONENT_LEVEL_DEDUP`) |

차분: [46e78907-to-56af1fe6-main.diff](46e78907-to-56af1fe6-main.diff) (제품 4파일, +37/−5).

**영향 프리셋 6개**:

- COMPOSITE_MOMENTUM, COMPOSITE_MOMENTUM_ICHIMOKU(CMI_V1), **COMPOSITE_MOMENTUM_ICHIMOKU_V2(#94)**
- COMPOSITE_MTF_MOMENTUM, COMPOSITE_MTF_MOMENTUM_CLOSED, COMPOSITE_REGIME_ROUTER
- GRID를 쓰지 않는 프리셋은 신호가 같고, 지문 키만 추가된다.

**지문 — 결정점**:

- `RulesetRegistry.base()`는 엔진 공통이라 `composite.*` 키를 모든 세션 지문에 싣는다(`RulesetRegistry.java:187`).
- 그래서 배포하면 **#203 지문도 바뀐다**. #203의 신호는 바뀌지 않는다(GRID 성분 없음). 이것은 기존 `composite.*` 상수 변경과 같은 관례다.
- 과거 구간과 새 구간은 지문으로 갈린다. 지문 변경 없이 GRID 프리셋만 분리하려면 지문 구성을 바꿔야 해서 최소안 밖이다.

**복구**: 세 생성 지점을 `new GridStrategy()`로 되돌리고 상수를 true로 둔다. 또는 세션 파라미터 `levelDedupEnabled=true`를 쓴다(대조군). 후자도 strategy.params로 지문이 갈린다.

**시험** ([candidate/](runs/candidate/)):

| 시험 | 결과 |
|---|---|
| CmiV2GridCompositeImpactTest (후보 기대값) | **7/7** |
| CompositePresetParityTest / CompositeStrategyEmaDeadbandTest(지문 리플렉션 가드) / CompositeStrategyTest / StrategySelectorTest | 7/7, 5/5, 15/15, 7/7 |
| GridStrategyLevelReleaseTest (단독 GRID) | 4/4 |
| GridVoteStateRestartReproTest (7ec8ec6c) | 2건 중 **1 실패 — 기대 실패 유지**. 단독 GRID 재기동 의존은 의도적으로 바꾸지 않았다 |

CmiV2GridCompositeImpactTest 7건의 내용:

- 200시드 분기 0 ([r3-probe-candidate.tsv](runs/candidate/r3-probe-candidate.tsv))
- 시드17·152가 모든 인스턴스에서 BUY
- 명시 `levelDedupEnabled=true`로 옛 HOLD 재현
- 나머지 GRID 프리셋 5종 시드1~20 분기 0
- 단독 GRID 불변
- 지문 키

**하지 않은 것**:

- web-api 통합 시험(`RulesetRegistryCompositionTest`는 키 포함 검사라 키 추가로 깨지지 않음 — 실행하지 않음)
- 전체 회귀·jar
- #94 설정 변경

**배포 판단 전 남은 경계**: 성분 상태를 없애면 GRID 하단 근접이 이어지는 동안 매 봉 BUY 투표가 나온다.

- 보유 중 재매수는 엔진의 세션 상태·미체결 BUY 검사가 막는다(`executeBuy`의 `hasPendingBuy`, 스캔 상태).
- 그러나 **청산 직후 같은 코인 재진입 빈도**는 늘 수 있다. 이는 손실 쿨다운 등 기존 관문의 몫이며, 실제 영향은 이 합성 시험으로 판정하지 않았다.

`strategy_profitability_proven=false`. 94 재개 여부 판단에는 이 후보의 배포 여부(Codex)가 선행이다.
