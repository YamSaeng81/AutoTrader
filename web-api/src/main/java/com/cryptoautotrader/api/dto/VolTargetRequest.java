package com.cryptoautotrader.api.dto;

import com.cryptoautotrader.core.risk.VolTargetProfile;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;

/**
 * 옵트인 역변동성 포지션 사이징(Volatility Targeting, VT) 요청 DTO.
 *
 * <p>미지정(null)이거나 {@code targetDailyVolPct}가 null이면 {@link #toProfileOrNull(VolTargetRequest)}가
 * {@code null}을 반환해 기존 v6 매매 규칙과 100% 동일하게 동작한다.</p>
 */
@Getter
@Setter
public class VolTargetRequest {

    /** 목표 일변동성(%, 허용 범위 0.5~10.0). H1 세션 전용. */
    @DecimalMin(value = "0.5", message = "targetDailyVolPct는 0.5% 이상이어야 합니다")
    @DecimalMax(value = "10.0", message = "targetDailyVolPct는 10.0% 이하여야 합니다")
    private BigDecimal targetDailyVolPct;

    /** 최소 비중 배수 하한 (허용 범위 0.10~1.00, 생략 시 0.25). */
    @DecimalMin(value = "0.10", message = "minScale은 0.10 이상이어야 합니다")
    @DecimalMax(value = "1.00", message = "minScale은 1.00 이하여야 합니다")
    private BigDecimal minScale;

    /** null 또는 비활성이면 {@code null}을 반환한다. */
    public static VolTargetProfile toProfileOrNull(VolTargetRequest req) {
        if (req == null || req.getTargetDailyVolPct() == null) {
            return null;
        }
        return VolTargetProfile.normalize(new VolTargetProfile(req.getTargetDailyVolPct(), req.getMinScale()));
    }
}
