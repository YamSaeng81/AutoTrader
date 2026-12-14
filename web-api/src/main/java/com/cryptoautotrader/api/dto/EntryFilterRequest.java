package com.cryptoautotrader.api.dto;

import com.cryptoautotrader.core.risk.EntryFilterProfile;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;
import java.util.Collection;

/**
 * 옵트인 진입 품질 필터(F1·F2·F3) 요청 DTO.
 *
 * <p>미지정(null) 또는 모든 조건이 비활성이면 {@link #toProfileOrNull(EntryFilterRequest)}가 {@code null}을 반환해
 * 기존 v6 매매 규칙과 100% 동일하게 동작한다.</p>
 */
@Getter
@Setter
public class EntryFilterRequest {

    /** F1: BTC H1 닫힌 종가가 480H SMA & 168H SMA 둘 다 미만이면 차단 (H1 전용). */
    private Boolean blockBtcBearMacro;

    /** F2: 진입 코인 직전 24시간 수익률(%) 하한 (0.0~20.0). */
    @DecimalMin(value = "0.0", message = "minCoinRet24hPct는 0.0% 이상이어야 합니다")
    @DecimalMax(value = "20.0", message = "minCoinRet24hPct는 20.0% 이하여야 합니다")
    private BigDecimal minCoinRet24hPct;

    /** F3: 신호 평가 닫힌 봉 거래량 / 직전 20봉 평균 거래량 하한 (1.0~10.0). */
    @DecimalMin(value = "1.0", message = "minVolumeRatio20은 1.0배 이상이어야 합니다")
    @DecimalMax(value = "10.0", message = "minVolumeRatio20은 10.0배 이하여야 합니다")
    private BigDecimal minVolumeRatio20;

    /** null 또는 모든 조건이 꺼져 있으면 {@code null}을 반환한다. */
    public static EntryFilterProfile toProfileOrNull(EntryFilterRequest req) {
        if (req == null) {
            return null;
        }
        boolean f1 = Boolean.TRUE.equals(req.getBlockBtcBearMacro());
        if (!f1 && req.getMinCoinRet24hPct() == null && req.getMinVolumeRatio20() == null) {
            return null;
        }
        return EntryFilterProfile.normalize(
                new EntryFilterProfile(f1, req.getMinCoinRet24hPct(), req.getMinVolumeRatio20()));
    }

    /**
     * 요청 시점 사전 제약 검증 (Claude 사전 감사 체크리스트 #3):
     * <ul>
     *   <li>F1(BTC 480H/168H SMA)은 H1 타임프레임 전용</li>
     *   <li>제한 시험 전략({@code DAILY_SMA20})은 진입 필터 옵트인 거부</li>
     * </ul>
     */
    public static void validateForRequest(EntryFilterProfile profile, String timeframe, Collection<String> strategies) {
        if (profile == null || !profile.isActive()) {
            return;
        }
        if (profile.blockBtcBearMacro() && !"H1".equalsIgnoreCase(timeframe)) {
            throw new IllegalArgumentException(
                    "F1(BTC 매크로 하락장 차단)은 H1 타임프레임 전용입니다 (요청 timeframe=" + timeframe + ")");
        }
        if (strategies != null) {
            for (String s : strategies) {
                if ("DAILY_SMA20".equalsIgnoreCase(s)) {
                    throw new IllegalArgumentException(
                            "제한 시험 전략 'DAILY_SMA20'에는 옵트인 진입 품질 필터를 적용할 수 없습니다.");
                }
            }
        }
    }
}
