package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.service.SupervisionLease;
import com.fasterxml.jackson.databind.JsonNode;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * 감시 임대 — {@code GET /api/v1/trading/supervision-lease}(상태), {@code POST /api/v1/trading/supervision-lease/renew}(부여·갱신) (12-02).
 *
 * <p>인증은 기존 정책 그대로({@code SecurityConfig}: 공개 경로 목록 밖 → Bearer 토큰 필요). GET 은 임대를 만들지 않고 검토 핀·토큰·주문 원문을 싣지 않는다.
 * POST 본문은 JSON 원형에서 형을 검사한다 — TTL 은 JSON 정수만(boolean·실수·문자열 거절), 모르는 키는 거절한다.</p>
 */
@RestController
@RequestMapping("/api/v1/trading/supervision-lease")
@RequiredArgsConstructor
public class SupervisionLeaseController {

    private static final Set<String> KEYS = Set.of("target", "holder", "productBootId", "pin", "ttlSeconds");

    private final SupervisionLease lease;

    @GetMapping
    public ResponseEntity<ApiResponse<Map<String, Object>>> get() {
        return ResponseEntity.ok(ApiResponse.ok(lease.view()));
    }

    @PostMapping("/renew")
    public ResponseEntity<ApiResponse<Map<String, Object>>> renew(@RequestBody(required = false) JsonNode body) {
        SupervisionLease.RenewRequest req = parse(body);
        if (req == null) {
            return ResponseEntity.badRequest().body(ApiResponse.error(SupervisionLease.BAD_REQUEST,
                    "본문 형식 오류 — target·holder·productBootId·pin 문자열, ttlSeconds 정수만"));
        }
        if (req.ttlSeconds() < 1 || req.ttlSeconds() > SupervisionLease.TTL_MAX_SECONDS) {
            SupervisionLease.RenewResult r = lease.renew(req);   // 실패 기록을 남기려고 서비스가 판정한다(연장 0)
            return ResponseEntity.badRequest().body(ApiResponse.error(r.code(), r.message()));
        }
        SupervisionLease.RenewResult r = lease.renew(req);
        if (!r.ok()) {
            return ResponseEntity.status(HttpStatus.CONFLICT).body(ApiResponse.error(r.code(), r.message()));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("target", r.target());
        out.put("firstGrant", r.firstGrant());
        out.put("remainingMillis", r.remainingMillis());
        out.put("productBootId", lease.productBootId());
        return ResponseEntity.ok(ApiResponse.ok(out));
    }

    /** 형이 틀리면 {@code null}. TTL 범위는 서비스가 판정한다(실패 기록). */
    static SupervisionLease.RenewRequest parse(JsonNode b) {
        if (b == null || !b.isObject() || b.size() != KEYS.size()) {
            return null;
        }
        var it = b.fieldNames();
        while (it.hasNext()) {
            if (!KEYS.contains(it.next())) {
                return null;
            }
        }
        for (String k : new String[]{"target", "holder", "productBootId", "pin"}) {
            if (!b.get(k).isTextual()) {
                return null;
            }
        }
        JsonNode ttl = b.get("ttlSeconds");
        if (!ttl.isIntegralNumber() || !ttl.canConvertToInt()) {
            return null;
        }
        return new SupervisionLease.RenewRequest(b.get("target").asText(), b.get("holder").asText(),
                b.get("productBootId").asText(), b.get("pin").asText(), ttl.intValue());
    }
}
