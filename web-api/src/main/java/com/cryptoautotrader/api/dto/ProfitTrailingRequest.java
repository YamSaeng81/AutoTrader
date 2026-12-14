package com.cryptoautotrader.api.dto;

import com.cryptoautotrader.core.risk.ProfitTrailingProfile;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;

/**
 * 옵트인 이익 구간 전용 트레일링 손절(SL) 요청 DTO.
 *
 * <p>null 또는 생략 시 기존 v6 기본 경로(비활성)로 동작한다.</p>
 */
@Getter
@Setter
public class ProfitTrailingRequest {

    @NotNull(message = "activationPct는 필수입니다")
    @DecimalMin(value = "1.0", message = "activationPct는 1.0% 이상이어야 합니다")
    @DecimalMax(value = "20.0", message = "activationPct는 20.0% 이하여야 합니다")
    private BigDecimal activationPct;

    @NotNull(message = "distancePct는 필수입니다")
    @DecimalMin(value = "1.0", message = "distancePct는 1.0% 이상이어야 합니다")
    @DecimalMax(value = "5.0", message = "distancePct는 5.0% 이하여야 합니다")
    private BigDecimal distancePct;

    @NotNull(message = "breakevenBufferPct는 필수입니다")
    @DecimalMin(value = "0.3", message = "breakevenBufferPct는 0.3% 이상이어야 합니다")
    @DecimalMax(value = "5.0", message = "breakevenBufferPct는 5.0% 이하여야 합니다")
    private BigDecimal breakevenBufferPct;

    /**
     * 코어 도메인 불변식(I4)을 검증해 {@link ProfitTrailingProfile}로 변환한다.
     *
     * @throws IllegalArgumentException 파라미터가 허용 범위 또는 {@code act >= dist + buf}를 위반할 때
     */
    public ProfitTrailingProfile toProfile() {
        return new ProfitTrailingProfile(activationPct, distancePct, breakevenBufferPct);
    }

    /** null 안전 변환 헬퍼 — 요청이 null이면 null(비활성) 반환. */
    public static ProfitTrailingProfile toProfileOrNull(ProfitTrailingRequest req) {
        return req != null ? req.toProfile() : null;
    }
}
