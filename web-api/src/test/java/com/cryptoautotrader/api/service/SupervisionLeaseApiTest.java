package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 감시 임대 API 직접 경계 (H2, 실제 HTTP·보안 필터 경유). 판정·저장·동시성은 {@link SupervisionLeasePgTest}(격리 PG).
 */
@DisplayName("감시 임대 API — 인증 필수·GET 은 임대를 만들지 않고 핀 미노출·본문 형 검사(boolean/실수/문자열 TTL)·TTL 범위·비활성 거절·정상 부여")
class SupervisionLeaseApiTest extends IntegrationTestBase {

    private static final String URL = "/api/v1/trading/supervision-lease";
    private static final String PIN = "c".repeat(64);
    private static final String HOLDER = "pair-cont-api";

    @LocalServerPort private int port;
    @Autowired private TestRestTemplate rest;
    @Autowired private SupervisionLease lease;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private JdbcTemplate jdbc;

    private final List<Long> dynIds = new ArrayList<>();

    @BeforeEach
    void start() {
        lease.configure(null, null, null, null);
    }

    @AfterEach
    void end() {
        lease.configure(null, null, null, null);
        for (Long id : dynIds) jdbc.update("DELETE FROM dynamic_session WHERE id = ?", id);
    }

    private Long newDynamic() {
        BigDecimal k = new BigDecimal("100000");
        Long id = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2").timeframe("H1")
                .initialCapital(k).availableKrw(k).totalAssetKrw(k)
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode("REAL")
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).build()).getId();
        dynIds.add(id);
        return id;
    }

    private ResponseEntity<String> call(HttpMethod m, String path, String body, boolean auth) {
        HttpHeaders h = new HttpHeaders();
        h.setContentType(MediaType.APPLICATION_JSON);
        if (auth) h.setBearerAuth(TEST_TOKEN);
        return rest.exchange("http://127.0.0.1:" + port + path, m, new HttpEntity<>(body, h), String.class);
    }

    private JsonNode json(ResponseEntity<String> r) throws Exception {
        return objectMapper.readTree(r.getBody());
    }

    private String body(String target, String ttlJson) {
        return "{\"target\":\"" + target + "\",\"holder\":\"" + HOLDER + "\",\"productBootId\":\"" + lease.productBootId()
                + "\",\"pin\":\"" + PIN + "\",\"ttlSeconds\":" + ttlJson + "}";
    }

    @Test
    @DisplayName("인증 없음 — GET·POST 모두 2xx 아님, 임대 0")
    void unauthenticated() throws Exception {
        Long d = newDynamic();
        lease.configure("DYNAMIC:" + d, HOLDER, PIN, "900");
        ResponseEntity<String> g = call(HttpMethod.GET, URL, null, false);
        ResponseEntity<String> p = call(HttpMethod.POST, URL + "/renew", body("DYNAMIC:" + d, "90"), false);
        System.out.println("[SLAPI] unauth get=" + g.getStatusCode() + " post=" + p.getStatusCode());
        assertThat(g.getStatusCode().is2xxSuccessful()).isFalse();
        assertThat(p.getStatusCode().is2xxSuccessful()).isFalse();
        assertThat(lease.view().toString()).contains("valid=false");
    }

    @Test
    @DisplayName("GET — 활성·설정 유효·기동 ID·대상 유효 상태, 핀 미노출, 반복 GET 이 임대를 만들지 않음")
    void getView() throws Exception {
        Long d = newDynamic();
        lease.configure("DYNAMIC:" + d, HOLDER, PIN, "900");
        JsonNode v = null;
        for (int i = 0; i < 3; i++) v = json(call(HttpMethod.GET, URL, null, true));
        System.out.println("[SLAPI] get " + v);
        assertThat(v.get("success").asBoolean()).isTrue();
        JsonNode data = v.get("data");
        assertThat(data.get("enabled").asBoolean()).isTrue();
        assertThat(data.get("configValid").asBoolean()).isTrue();
        assertThat(data.get("productBootId").asText()).isEqualTo(lease.productBootId());
        assertThat(data.get("targets").get(0).get("target").asText()).isEqualTo("DYNAMIC:" + d);
        assertThat(data.get("targets").get(0).get("valid").asBoolean()).isFalse();
        assertThat(v.toString()).doesNotContain(PIN).doesNotContain(TEST_TOKEN);
    }

    @Test
    @DisplayName("본문 형 — TTL boolean/실수/문자열/null·키 누락/추가·문자열 아닌 대상은 400 BAD_REQUEST, TTL 0/음수/91 은 400 TTL_INVALID, 임대 0")
    void bodyTypes() throws Exception {
        Long d = newDynamic();
        lease.configure("DYNAMIC:" + d, HOLDER, PIN, "900");
        String t = "DYNAMIC:" + d;
        Map<String, String> cases = new LinkedHashMap<>();
        cases.put("ttl-true", body(t, "true"));
        cases.put("ttl-90.0", body(t, "90.0"));
        cases.put("ttl-string", body(t, "\"90\""));
        cases.put("ttl-null", body(t, "null"));
        cases.put("ttl-huge", body(t, "99999999999"));
        cases.put("missing-key", "{\"target\":\"" + t + "\",\"holder\":\"" + HOLDER + "\",\"pin\":\"" + PIN + "\",\"ttlSeconds\":90}");
        cases.put("extra-key", body(t, "90").replace("}", ",\"expiresAt\":\"2099-01-01T00:00:00Z\"}"));
        cases.put("target-number", body(t, "90").replace("\"" + t + "\"", "94"));
        cases.put("array", "[1]");
        cases.put("ttl-0", body(t, "0"));
        cases.put("ttl-neg", body(t, "-1"));
        cases.put("ttl-91", body(t, "91"));
        Map<String, String> got = new LinkedHashMap<>();
        for (var e : cases.entrySet()) {
            ResponseEntity<String> r = call(HttpMethod.POST, URL + "/renew", e.getValue(), true);
            JsonNode j = json(r);
            got.put(e.getKey(), r.getStatusCode().value() + " " + (j.has("error") ? j.get("error").get("code").asText() : "-"));
        }
        System.out.println("[SLAPI] types " + got);
        String bad = "400 " + SupervisionLease.BAD_REQUEST;
        String ttl = "400 " + SupervisionLease.TTL_INVALID;
        assertThat(got).containsExactly(Map.entry("ttl-true", bad), Map.entry("ttl-90.0", bad), Map.entry("ttl-string", bad),
                Map.entry("ttl-null", bad), Map.entry("ttl-huge", bad), Map.entry("missing-key", bad), Map.entry("extra-key", bad),
                Map.entry("target-number", bad), Map.entry("array", bad), Map.entry("ttl-0", ttl), Map.entry("ttl-neg", ttl),
                Map.entry("ttl-91", ttl));
        assertThat(lease.view().toString()).contains("valid=false");
    }

    @Test
    @DisplayName("비활성이면 409 DISABLED, 활성·조용한 대상의 정상 요청은 200 최초 부여 → 다음은 갱신")
    void disabledThenGrant() throws Exception {
        Long d = newDynamic();
        ResponseEntity<String> off = call(HttpMethod.POST, URL + "/renew", body("DYNAMIC:" + d, "90"), true);
        lease.configure("DYNAMIC:" + d, HOLDER, PIN, "900");
        ResponseEntity<String> first = call(HttpMethod.POST, URL + "/renew", body("DYNAMIC:" + d, "90"), true);
        ResponseEntity<String> second = call(HttpMethod.POST, URL + "/renew", body("DYNAMIC:" + d, "90"), true);
        System.out.println("[SLAPI] off=" + off.getStatusCode() + " " + off.getBody() + " first=" + first.getBody() + " second=" + second.getBody());
        assertThat(off.getStatusCode().value()).isEqualTo(409);
        assertThat(json(off).get("error").get("code").asText()).isEqualTo(SupervisionLease.DISABLED);
        assertThat(first.getStatusCode().value()).isEqualTo(200);
        assertThat(json(first).get("data").get("firstGrant").asBoolean()).isTrue();
        assertThat(json(second).get("data").get("firstGrant").asBoolean()).isFalse();
        assertThat(first.getBody()).doesNotContain(PIN);
    }
}
