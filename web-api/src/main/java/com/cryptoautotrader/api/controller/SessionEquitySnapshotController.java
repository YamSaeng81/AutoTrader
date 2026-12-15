package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.Granularity;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SessionKind;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SnapshotSeriesResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;

/**
 * <b>FD03 1차 — 세션별 순자산 스냅숏 단건 조회 API</b> (2026-12-15).
 *
 * <p>일괄·목록·집계·랭킹 엔드포인트는 제공하지 않고 단건 시계열({@code GET /api/v1/trading/equity-snapshots/{kind}/{sessionId}})
 * 하나만 노출한다. {@code SecurityConfig} 의 {@code anyRequest().authenticated()} 정책에 자동 포함되며,
 * 보호 66세션({@code PAPER #522..587} 및 추가 제외 목록)은 서비스 계층에서 HTTP 403 으로 거절한다.</p>
 */
@RestController
@RequestMapping("/api/v1/trading/equity-snapshots")
@RequiredArgsConstructor
public class SessionEquitySnapshotController {

    private final SessionEquitySnapshotService snapshotService;

    /**
     * 단건 세션의 순자산 스냅숏 시계열을 버킷 시각 오름차순으로 조회한다.
     *
     * @param kind        세션 종류({@code LIVE}, {@code DYNAMIC}, {@code PAPER}, {@code DYN_PAPER})
     * @param sessionId   세션 PK(양수)
     * @param granularity 수집 주기({@code M1} 또는 {@code H1}; 생략 시 실자금 {@code M1}, 모의 {@code H1})
     * @param from        조회 시작 버킷 시각(ISO-8601 UTC, 포함, 선택)
     * @param to          조회 종료 버킷 시각(ISO-8601 UTC, 포함, 선택)
     * @param limit       최대 반환 건수(1~2000, 생략 시 200)
     * @return 단건 세션 스냅숏 시계열 응답
     */
    @GetMapping("/{kind}/{sessionId}")
    public ApiResponse<SnapshotSeriesResponse> getSessionSnapshots(
            @PathVariable SessionKind kind,
            @PathVariable long sessionId,
            @RequestParam(required = false) Granularity granularity,
            @RequestParam(required = false) Instant from,
            @RequestParam(required = false) Instant to,
            @RequestParam(required = false) Integer limit
    ) {
        return ApiResponse.ok(snapshotService.querySnapshots(kind, sessionId, granularity, from, to, limit));
    }
}
