package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.strategy.StrategySignal;
import lombok.Getter;
import lombok.RequiredArgsConstructor;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.concurrent.ThreadLocalRandom;

/**
 * 통합 청산/리스크 판정기 — 순수 계산 로직만 포함.
 * 백테스트·모의매매·실전매매 모두 이 클래스를 통해 동일한 규칙을 적용한다.
 *
 * <p>상태를 갖지 않는다 (stateless). 포지션 상태는 호출자가 관리.</p>
 */
@RequiredArgsConstructor
public class ExitRuleChecker {

    private static final int SCALE = 8;

    private final ExitRuleConfig config;

    // ── 결과 타입 ─────────────────────────────────────────────

    @Getter
    @RequiredArgsConstructor
    public static class StopLevels {
        private final BigDecimal stopLossPrice;
        private final BigDecimal takeProfitPrice;
    }

    public enum ExitType { NONE, STOP_LOSS, TAKE_PROFIT }

    @Getter
    @RequiredArgsConstructor
    public static class ExitCheck {
        private final boolean shouldExit;
        private final BigDecimal exitPrice;
        private final String reason;
        private final ExitType type;
        /** 같은 캔들에서 SL·TP 양쪽이 모두 터치된 경우 true — 보수적으로 SL 로 처리되지만 소비자가 알 수 있도록 플래그. */
        private final boolean ambiguous;

        public static ExitCheck none() {
            return new ExitCheck(false, null, null, ExitType.NONE, false);
        }

        public static ExitCheck stopLoss(BigDecimal price, String reason, boolean ambiguous) {
            return new ExitCheck(true, price, reason, ExitType.STOP_LOSS, ambiguous);
        }

        public static ExitCheck takeProfit(BigDecimal price, String reason) {
            return new ExitCheck(true, price, reason, ExitType.TAKE_PROFIT, false);
        }
    }

    // ── SL/TP 초기 계산 ───────────────────────────────────────

    /**
     * 진입 시점 SL/TP 가격을 계산한다.
     * 전략이 제안한 값(suggestedStopLoss/TakeProfit)이 있으면 우선 사용,
     * 없으면 ExitRuleConfig 기본값으로 계산한다.
     *
     * @param entryPrice 진입가
     * @param signal     전략 신호 (null 가능)
     * @return SL/TP 가격 쌍
     */
    public StopLevels calculateStopLevels(BigDecimal entryPrice, StrategySignal signal) {
        return calculateStopLevels(entryPrice, signal, null);
    }

    /**
     * ATR 값을 함께 받는 오버로드 — {@code atrStopLossEnabled}가 켜져 있고 atr이 유효하면
     * 손절폭을 ATR × atrMultiplier(상/하한 클램프)로 산정한다. 그 외에는 기존 고정 %와 동일하다.
     *
     * @param atr 진입 시점 ATR (없으면 null — 고정 % 손절로 폴백)
     */
    public StopLevels calculateStopLevels(BigDecimal entryPrice, StrategySignal signal, BigDecimal atr) {
        BigDecimal slPct = resolveStopLossPct(entryPrice, atr);
        BigDecimal tpPct = slPct.multiply(config.getTakeProfitMultiplier());

        BigDecimal sl = (signal != null && signal.getSuggestedStopLoss() != null)
                ? signal.getSuggestedStopLoss()
                : entryPrice.multiply(BigDecimal.ONE.subtract(slPct))
                        .setScale(SCALE, RoundingMode.HALF_DOWN);

        BigDecimal tp = (signal != null && signal.getSuggestedTakeProfit() != null)
                ? signal.getSuggestedTakeProfit()
                : entryPrice.multiply(BigDecimal.ONE.add(tpPct))
                        .setScale(SCALE, RoundingMode.HALF_UP);

        return new StopLevels(sl, tp);
    }

    /**
     * 손절폭(진입가 대비 비율, 0.05 = 5%)을 계산한다 — ATR 비활성/무효 시 고정 stopLossPct로 폴백.
     * 리스크 기반 포지션 사이징에서 진입 전 예상 손절 거리를 미리 알아야 할 때도 사용한다.
     */
    public BigDecimal resolveStopLossPct(BigDecimal entryPrice, BigDecimal atr) {
        BigDecimal fixedPct = config.getStopLossPct().divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP);
        if (!config.isAtrStopLossEnabled() || atr == null || atr.compareTo(BigDecimal.ZERO) <= 0
                || entryPrice == null || entryPrice.compareTo(BigDecimal.ZERO) <= 0) {
            return fixedPct;
        }
        BigDecimal atrPct = atr.multiply(config.getAtrMultiplier())
                .divide(entryPrice, 6, RoundingMode.HALF_UP);
        BigDecimal minPct = config.getMinAtrStopLossPct().divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP);
        BigDecimal maxPct = config.getMaxAtrStopLossPct().divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP);
        return atrPct.max(minPct).min(maxPct);
    }

    // ── 캔들 기반 청산 체크 (백테스트용) ───────────────────────

    /**
     * 캔들의 고가/저가로 SL/TP 도달 여부를 판정한다.
     * 보수적으로 SL을 먼저 체크한다 (양쪽 모두 해당 시 손절 우선).
     *
     * @param candleLow  캔들 저가
     * @param candleHigh 캔들 고가
     * @param sl         현재 손절가
     * @param tp         현재 익절가
     * @return 청산 판정 결과
     */
    public ExitCheck checkCandleExit(BigDecimal candleLow, BigDecimal candleHigh,
                                      BigDecimal sl, BigDecimal tp) {
        boolean slHit = sl != null && candleLow.compareTo(sl) <= 0;
        boolean tpHit = tp != null && candleHigh.compareTo(tp) >= 0;

        // 손절 우선 (보수적) — 단, 양쪽 모두 터치된 경우는 ambiguous 플래그로 표시
        if (slHit) {
            return ExitCheck.stopLoss(sl,
                    "손절 발동 — 저가 " + candleLow + " ≤ 손절가 " + sl
                            + (tpHit ? " (경고: TP 도 동일 캔들에서 터치됨 — 경로 불확정)" : ""),
                    tpHit);
        }
        if (tpHit) {
            return ExitCheck.takeProfit(tp, "익절 발동 — 고가 " + candleHigh + " ≥ 익절가 " + tp);
        }
        return ExitCheck.none();
    }

    // ── OHLC 경로 재구성 기반 청산 체크 (intra-H1 정확도 향상) ──

    /**
     * OHLC 4-point 경로 재구성으로 SL/TP 도달 순서를 판정한다.
     *
     * <p>기존 {@link #checkCandleExit}는 고가·저가만으로 판정하므로
     * 동일 캔들에서 SL·TP 양쪽이 모두 터치된 경우 항상 SL 우선(보수적)이었다.
     * 이 메서드는 Open 가격이 Low·High 중 어느 쪽에 더 가까운지를 보고
     * 캔들 내 가격 이동 방향(선도 방향)을 추정한다.
     *
     * <p>판정 우선순위:
     * <ol>
     *   <li>갭 감지: Open 자체가 SL/TP를 이미 넘어선 경우 → Open가 체결</li>
     *   <li>단방향 터치: SL 또는 TP 중 하나만 → 해당 가격 반환</li>
     *   <li>양방향 터치 — Open-Low 거리 vs Open-High 거리 비교:
     *       더 가까운 방향이 선도 → 먼저 터치한 것으로 판정</li>
     *   <li>동일 거리 → Close 방향(상승/하락 마감) 으로 결정</li>
     *   <li>Doji 등 완전 대칭 → Monte Carlo 200회 시뮬레이션</li>
     * </ol>
     *
     * @param open  해당 캔들 시가
     * @param high  해당 캔들 고가
     * @param low   해당 캔들 저가
     * @param close 해당 캔들 종가
     * @param sl    현재 손절가 (0 또는 null이면 미적용)
     * @param tp    현재 익절가 (0 또는 null이면 미적용)
     */
    public ExitCheck checkCandleExitWithPath(BigDecimal open, BigDecimal high, BigDecimal low,
                                              BigDecimal close, BigDecimal sl, BigDecimal tp) {
        boolean slActive = sl != null && sl.compareTo(BigDecimal.ZERO) > 0;
        boolean tpActive = tp != null && tp.compareTo(BigDecimal.ZERO) > 0;

        // 갭 체결: 오픈가 자체가 SL/TP를 넘어선 경우 — 오픈가 그대로 체결
        if (slActive && open.compareTo(sl) <= 0) {
            boolean alsoTp = tpActive && high.compareTo(tp) >= 0;
            return ExitCheck.stopLoss(open,
                    "갭 손절 — 오픈가 " + open + " ≤ SL " + sl, alsoTp);
        }
        if (tpActive && open.compareTo(tp) >= 0) {
            return ExitCheck.takeProfit(open,
                    "갭 익절 — 오픈가 " + open + " ≥ TP " + tp);
        }

        boolean slHit = slActive && low.compareTo(sl) <= 0;
        boolean tpHit = tpActive && high.compareTo(tp) >= 0;

        if (!slHit && !tpHit) return ExitCheck.none();
        if (slHit && !tpHit) return ExitCheck.stopLoss(sl,
                "손절 — 저가 " + low + " ≤ SL " + sl, false);
        if (!slHit) return ExitCheck.takeProfit(tp,
                "익절 — 고가 " + high + " ≥ TP " + tp);

        // 양방향 터치 — 경로 재구성
        BigDecimal distToLow  = open.subtract(low);   // open ≥ low  → ≥ 0
        BigDecimal distToHigh = high.subtract(open);  // high ≥ open → ≥ 0
        int cmp = distToLow.compareTo(distToHigh);

        if (cmp < 0) {
            // Open이 Low에 더 가깝다 → 하락 선도 → SL 먼저
            return ExitCheck.stopLoss(sl,
                    String.format("손절 우선 (경로재구성: Low 선도, open-low=%.2f < high-open=%.2f) — SL=%s, TP=%s",
                            distToLow.doubleValue(), distToHigh.doubleValue(), sl, tp), true);
        }
        if (cmp > 0) {
            // Open이 High에 더 가깝다 → 상승 선도 → TP 먼저
            return ExitCheck.takeProfit(tp,
                    String.format("익절 우선 (경로재구성: High 선도, high-open=%.2f > open-low=%.2f) — SL=%s, TP=%s",
                            distToHigh.doubleValue(), distToLow.doubleValue(), sl, tp));
        }

        // 동일 거리 → Close 방향으로 2차 결정
        int closeCmp = close.compareTo(open);
        if (closeCmp < 0) {
            return ExitCheck.stopLoss(sl,
                    "손절 우선 (Close 방향: 하락 마감) — SL=" + sl + ", TP=" + tp, true);
        }
        if (closeCmp > 0) {
            return ExitCheck.takeProfit(tp,
                    "익절 우선 (Close 방향: 상승 마감) — SL=" + sl + ", TP=" + tp);
        }

        // Doji 또는 완전 대칭 → Monte Carlo
        return resolveByMonteCarlo(open, sl, tp);
    }

    /**
     * SL·TP 동시 터치 & 경로 결정 불가 시 Monte Carlo 시뮬레이션으로 체결 결과를 결정한다.
     *
     * <p>Open에서 시작해 SL 또는 TP에 먼저 도달하는 랜덤 워크를 {@value #MC_SIMS}회 시뮬레이션한다.
     * 각 스텝 크기는 (TP−SL)/{@value #MC_STEPS} — H1 캔들 내 약 3분 간격을 모사한다.
     * SL 선도 확률 ≥ 50%이면 손절, 미만이면 익절로 처리한다.
     */
    private static final int MC_SIMS  = 200;
    private static final int MC_STEPS = 20;

    private ExitCheck resolveByMonteCarlo(BigDecimal open, BigDecimal sl, BigDecimal tp) {
        double o = open.doubleValue();
        double s = sl.doubleValue();
        double t = tp.doubleValue();
        double step = (t - s) / MC_STEPS;
        if (step <= 0) {
            return ExitCheck.stopLoss(sl, "손절 우선 (MC fallback — 구간 이상)", true);
        }

        ThreadLocalRandom rng = ThreadLocalRandom.current();
        int slFirst = 0;
        for (int i = 0; i < MC_SIMS; i++) {
            double price = o;
            for (int j = 0; j < MC_STEPS; j++) {
                price += rng.nextBoolean() ? step : -step;
                if (price <= s) { slFirst++; break; }
                if (price >= t) break;
            }
        }

        double pSl = (double) slFirst / MC_SIMS;
        if (pSl >= 0.5) {
            return ExitCheck.stopLoss(sl,
                    String.format("손절 우선 (MC: SL 선도 확률 %.0f%%) — SL=%s, TP=%s",
                            pSl * 100, sl, tp), true);
        }
        return ExitCheck.takeProfit(tp,
                String.format("익절 우선 (MC: TP 선도 확률 %.0f%%) — SL=%s, TP=%s",
                        (1 - pSl) * 100, sl, tp));
    }

    // ── 현재가 기반 청산 체크 (모의매매·실전매매용) ─────────────

    /**
     * 현재 가격으로 SL/TP 도달 여부를 판정한다.
     *
     * @param currentPrice 현재가
     * @param sl           현재 손절가
     * @param tp           현재 익절가
     * @return 청산 판정 결과
     */
    public ExitCheck checkPriceExit(BigDecimal currentPrice, BigDecimal sl, BigDecimal tp) {
        if (sl != null && currentPrice.compareTo(sl) <= 0) {
            return ExitCheck.stopLoss(currentPrice,
                    "손절 발동 — 현재가 " + currentPrice + " ≤ 손절가 " + sl, false);
        }
        if (tp != null && currentPrice.compareTo(tp) >= 0) {
            return ExitCheck.takeProfit(currentPrice,
                    "익절 발동 — 현재가 " + currentPrice + " ≥ 익절가 " + tp);
        }
        return ExitCheck.none();
    }

    // ── 트레일링 스탑 갱신 ────────────────────────────────────

    /**
     * 트레일링 스탑 레벨을 갱신한다 — <b>TP만 래칫 상향한다. SL은 절대 조이지 않는다.</b>
     *
     * <ul>
     *   <li>수익 중 + 고가 갱신 → TP를 고점 × (1 − trailingTpMargin)으로 래칫(단방향 상향)</li>
     *   <li>SL은 입력값 그대로 반환 — 하락 방어는 진입 시점에 확정된 ATR 기반 SL이 담당한다</li>
     * </ul>
     *
     * <h3>손실 구간 SL 조임 제거 (2026-09-08)</h3>
     * <p>이전에는 저가가 진입가 아래면 SL을 {@code 저점 × (1 − trailingSlMargin)}으로 상향했다.
     * 이는 <b>LIVE에서 2026-08-06에 이미 제거한 것과 동일한 구조적 오류</b>다
     * ({@code LiveTradingService} 급락 처리 주석 참조). 그때 LIVE·DYNAMIC만 고쳤고
     * 이 메서드는 PAPER 전용 경로라 누락돼 한 달 넘게 살아 있었다.</p>
     *
     * <p><b>운영 실측 (2026-09-07 기준, RUNNING 페이퍼 세션 96개)</b>:
     * {@code virtual_balance.stop_loss_pct = 5.00}, ATR 기반 진입 SL 폭도 정상이었는데
     * {@code position.stop_loss_price}는 진입가 대비 <b>평균 −0.43%</b>로 찍혀 있었다.
     * 호출부가 현재가를 candleHigh/candleLow 양쪽에 넣으므로, 가격이 진입가를 <b>단 1틱</b>만
     * 밑돌아도 SL이 즉시 {@code 현재가 × 0.997}로 끌어올려진다 — 5% 손절이 0.3% 손절로
     * 바뀌는 것이다. 결과: 청산 534건 중 <b>STOP_LOSS 456건(85.4%)</b>, 손절 평균 보유시간
     * <b>0.9시간</b>, 승률 13%, 누적 −1,270만원. 정상 등락에 전량 휩쏘로 털린 것이다.</p>
     *
     * <p>익절 트레일링(TP 상향)은 이익을 잠그는 <b>반대 방향</b>이라 그대로 유지한다.</p>
     *
     * <p>{@code trailingSlMargin} 설정값은 더 이상 이 계산에 쓰이지 않는다. 규칙 지문
     * ({@code RulesetFingerprint})에는 그대로 남겨 둔다 — 제거 전후 표본이 섞이지 않도록
     * 지문이 달라져야 하기 때문이다.</p>
     *
     * <h3>세 엔진 공용 (2026-09-08)</h3>
     * <p>LIVE·DYNAMIC·PAPER 가 모두 이 메서드를 호출한다. 그 전에는 LIVE 가 급등 감지
     * (30초 +2.0%)에 걸린 틱에서만 자체 공식으로 TP 를 올렸고, DYNAMIC 은 트레일링이
     * 아예 없었으며, PAPER 만 매 틱 갱신했다 — <b>같은 전략이 엔진마다 다르게 청산됐다.</b>
     * {@code ExitRuleCalculator} 와 같은 이유로 한 함수로 모은다.</p>
     *
     * <p>{@code candleLow} 파라미터는 손실 구간 SL 조임과 함께 제거했다. 남겨 두면 세 호출부가
     * 의미 없는 인자를 넘기게 되고, 그 자리가 조임 로직이 되살아나는 자리가 된다.</p>
     *
     * @param candleHigh  현재 캔들 고가 (또는 현재가)
     * @param entryPrice  진입가
     * @param currentSl   현재 손절가 — 그대로 반환된다
     * @param currentTp   현재 익절가
     * @return 갱신된 SL/TP (변화 없으면 입력값 그대로)
     */
    public StopLevels updateTrailingStops(BigDecimal candleHigh, BigDecimal entryPrice,
                                           BigDecimal currentSl, BigDecimal currentTp) {
        if (!config.isTrailingEnabled()) {
            return new StopLevels(currentSl, currentTp);
        }

        BigDecimal newTp = currentTp;

        // 수익 구간: 고가가 진입가를 넘으면 TP 래칫 상향 (단방향)
        if (candleHigh.compareTo(entryPrice) > 0) {
            BigDecimal trailedTp = candleHigh.multiply(
                    BigDecimal.ONE.subtract(config.getTrailingTpMargin()))
                    .setScale(SCALE, RoundingMode.HALF_UP);
            if (trailedTp.compareTo(newTp) > 0) {
                newTp = trailedTp;
            }
        }

        // 손실 구간 SL 조임 — 2026-09-08 제거 (위 javadoc 참조). SL은 손대지 않는다.
        return new StopLevels(currentSl, newTp);
    }

    /**
     * 옵트인 이익 구간 전용 트레일링 손절(SL) 계산 — 2026-09-08 재발 방지 불변식(I1~I7)을 강제한다.
     *
     * <ul>
     *   <li>I1: {@code observedHigh < basePrice × (1 + act/100)} 이면 {@code currentSl} 그대로 반환</li>
     *   <li>I2: 새 SL은 항상 {@code currentSl} 이상(단방향 상향 래칫)</li>
     *   <li>I3: 갱신된 SL은 항상 {@code basePrice × (1 + buf/100)} 이상(본전+비용 버퍼 보장)</li>
     *   <li>I5: 관측 최고가({@code observedHigh})만 입력으로 받으며 저가·손실 인자를 받지 않는다</li>
     *   <li>I7: {@code profile == null}이면 계산·반올림 없이 {@code currentSl} 그대로 반환</li>
     * </ul>
     *
     * @param profile      이익 구간 트레일링 프로파일 (null이면 비활성)
     * @param observedHigh 관측된 고가(백테스트: 마감 봉 고가, 실시간: 현재가)
     * @param basePrice    진입 기준가(매수 평균가 또는 진입가)
     * @param currentSl    현재 손절가
     * @return 갱신된 손절가 (조건 미달 또는 비활성 시 {@code currentSl} 동일 인스턴스 반환)
     */
    public BigDecimal applyProfitTrailingSl(ProfitTrailingProfile profile,
                                            BigDecimal observedHigh,
                                            BigDecimal basePrice,
                                            BigDecimal currentSl) {
        if (profile == null || observedHigh == null || basePrice == null
                || basePrice.compareTo(BigDecimal.ZERO) <= 0) {
            return currentSl;
        }

        BigDecimal hundred = BigDecimal.valueOf(100);
        BigDecimal activationPrice = basePrice.multiply(
                BigDecimal.ONE.add(profile.activationPct().divide(hundred, SCALE, RoundingMode.HALF_UP)));
        if (observedHigh.compareTo(activationPrice) < 0) {
            return currentSl;
        }

        BigDecimal breakevenFloor = basePrice.multiply(
                BigDecimal.ONE.add(profile.breakevenBufferPct().divide(hundred, SCALE, RoundingMode.HALF_UP)))
                .setScale(SCALE, RoundingMode.HALF_UP);
        BigDecimal trailedSl = observedHigh.multiply(
                BigDecimal.ONE.subtract(profile.distancePct().divide(hundred, SCALE, RoundingMode.HALF_UP)))
                .setScale(SCALE, RoundingMode.HALF_DOWN);
        BigDecimal candidate = breakevenFloor.max(trailedSl);

        if (currentSl != null && currentSl.compareTo(candidate) >= 0) {
            return currentSl;
        }
        return candidate;
    }

    /**
     * 현재 손절 청산이 옵트인 이익 구간 트레일링 SL({@code TRAILING_STOP})에 의한 익절인지 판정한다.
     *
     * <p>{@code profile == null}이면 항상 {@code false}를 반환하여 기본 경로의 {@code STOP_LOSS}
     * 집계와 알림을 그대로 보존한다.</p>
     */
    public static boolean isProfitTrailingExit(ProfitTrailingProfile profile,
                                               BigDecimal stopLossPrice,
                                               BigDecimal basePrice) {
        return profile != null
                && stopLossPrice != null
                && basePrice != null
                && basePrice.compareTo(BigDecimal.ZERO) > 0
                && stopLossPrice.compareTo(basePrice) > 0;
    }

    // ── 전략 SELL 신호 게이트 ─────────────────────────────────

    /**
     * 전략 SELL 신호를 실제로 체결할지 판정한다 — 실전매매(LiveTradingService/
     * DynamicTradingService)의 최소보유시간·본전청산차단 규칙과 동일하다. SL/TP는 이 게이트와
     * 무관하게 항상 별도 경로로 동작하므로, 이 메서드는 오직 "전략 신호에 의한" SELL에만 적용한다.
     *
     * @param heldMinutes 진입 후 경과 시간(분)
     * @param pnlPct      현재 손익률(%) — (currentPrice − entryPrice) / entryPrice × 100
     * @return true면 SELL 체결 허용, false면 무시(HOLD 취급)
     */
    public boolean allowsSignalExit(long heldMinutes, BigDecimal pnlPct) {
        return allowsSignalExit(heldMinutes, pnlPct, null);
    }

    /**
     * 타임프레임 비례 최소 보유시간({@link SignalExitGate#resolveMinHoldMinutes})을 적용해
     * 전략 SELL 신호 체결 가능 여부를 판정한다.
     *
     * @param heldMinutes 진입 후 경과 시간(분)
     * @param pnlPct      현재 손익률(%)
     * @param timeframe   타임프레임 코드(예: "M15", "H1"), null이면 설정 분 값 그대로 사용
     * @return true면 SELL 체결 허용, false면 무시(HOLD 취급)
     */
    public boolean allowsSignalExit(long heldMinutes, BigDecimal pnlPct, String timeframe) {
        // 2026-09-08: 판정을 SignalExitGate 로 위임했다. 그 전에는 같은 조건식이 네 벌
        // (백테스트 + 세 매매 엔진) 이었고, 한쪽 부등호만 바뀌어도 아무도 모르는 상태였다.
        long effectiveMinHold = SignalExitGate.resolveMinHoldMinutes(
                timeframe, config.getMinHoldMinutesForSignalExit());
        return SignalExitGate.decide(heldMinutes, pnlPct,
                effectiveMinHold,
                config.getMinPnlPctForSignalExit(),
                config.getLossEscapeThresholdPct()).allowed();
    }

    // ── 포지션 사이징 ─────────────────────────────────────────

    /**
     * 투자 금액을 계산한다.
     *
     * @param availableCapital 가용 자금 (KRW)
     * @return 투자 금액 (KRW), 최소 금액 미만이면 BigDecimal.ZERO
     */
    public BigDecimal calculateInvestAmount(BigDecimal availableCapital) {
        return calculateInvestAmount(availableCapital, null, null);
    }

    /**
     * 손절 거리 기반 리스크 사이징 오버로드 — {@code riskBasedSizingEnabled}가 켜져 있고
     * stopLossDistancePct가 유효하면 "1회 허용 손실(riskPerTradePct × 계좌총액) / 손절 거리"로
     * 투자금을 산정한다. investRatio × availableCapital을 상한으로 캡해, 손절폭이 매우 좁은
     * 상황에서 과도하게 몰빵되는 것을 방지한다. 그 외에는 기존 정률 사이징과 동일하다.
     *
     * @param accountEquity        허용 손실 계산 기준 계좌 총액 (null이면 availableCapital 사용)
     * @param stopLossDistancePct  진입가 대비 손절 거리(%, 양수). null/0 이하이면 리스크 사이징 비활성
     */
    public BigDecimal calculateInvestAmount(BigDecimal availableCapital, BigDecimal accountEquity,
                                             BigDecimal stopLossDistancePct) {
        BigDecimal ratioAmount = availableCapital.multiply(config.getInvestRatio())
                .setScale(0, RoundingMode.HALF_UP);

        BigDecimal amount = ratioAmount;
        if (config.isRiskBasedSizingEnabled()
                && stopLossDistancePct != null && stopLossDistancePct.compareTo(BigDecimal.ZERO) > 0) {
            BigDecimal equity = accountEquity != null ? accountEquity : availableCapital;
            BigDecimal riskAmount = equity.multiply(config.getRiskPerTradePct())
                    .divide(BigDecimal.valueOf(100), 8, RoundingMode.HALF_UP);
            BigDecimal stopFraction = stopLossDistancePct.divide(BigDecimal.valueOf(100), 8, RoundingMode.HALF_UP);
            if (stopFraction.compareTo(BigDecimal.ZERO) > 0) {
                BigDecimal riskBasedAmount = riskAmount.divide(stopFraction, 0, RoundingMode.HALF_UP);
                amount = riskBasedAmount.min(ratioAmount);
            }
            // scale 8 반올림 후 0 이 된 초미세 손절폭 — 무한대 리스크 금액이므로 정률 상한(ratioAmount)으로 폴백
        }

        if (amount.compareTo(config.getMinInvestAmount()) < 0) {
            return BigDecimal.ZERO;
        }
        return amount;
    }

    // ── Config 접근자 (외부에서 개별 값 참조 시) ──────────────

    public ExitRuleConfig getConfig() {
        return config;
    }
}
