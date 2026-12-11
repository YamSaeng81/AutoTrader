package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.core.env.SystemEnvironmentPropertySource;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/** 감시 임대 설정 해석(순수) — 전부 비면 비활성, 하나라도 있으면 전부 필요·형식 검사. 기동마다 다른 bootId. */
@DisplayName("감시 임대 설정 해석 — 비활성·부분 설정·형식 오류·정상, 기동 ID 는 인스턴스마다 다름")
class SupervisionLeaseConfigTest {

    private static final String PIN = "0123456789abcdef".repeat(4);

    @Test
    @DisplayName("전부 비면 비활성, 부분·형식 오류는 무효(문제 문구에 핀 값 없음), 정상 해석")
    void parse() {
        assertThat(SupervisionLease.parse(null, null, null, null).enabled()).isFalse();
        assertThat(SupervisionLease.parse("", " ", "", "").enabled()).isFalse();
        Map<String, String[]> bad = new LinkedHashMap<>();
        bad.put("members-only", new String[]{"DYNAMIC:94", "", "", ""});
        bad.put("no-grace", new String[]{"DYNAMIC:94", "h", PIN, ""});
        bad.put("member-format", new String[]{"DYNAMIC-94", "h", PIN, "900"});
        bad.put("member-paper-kind", new String[]{"PAPER:94", "h", PIN, "900"});
        bad.put("member-zero", new String[]{"DYNAMIC:0", "h", PIN, "900"});
        bad.put("member-dup", new String[]{"DYNAMIC:94,DYNAMIC:94", "h", PIN, "900"});
        bad.put("holder-space", new String[]{"DYNAMIC:94", "a b", PIN, "900"});
        bad.put("pin-upper", new String[]{"DYNAMIC:94", "h", PIN.toUpperCase(), "900"});
        bad.put("pin-short", new String[]{"DYNAMIC:94", "h", "abc", "900"});
        bad.put("grace-59", new String[]{"DYNAMIC:94", "h", PIN, "59"});
        bad.put("grace-3601", new String[]{"DYNAMIC:94", "h", PIN, "3601"});
        bad.put("grace-text", new String[]{"DYNAMIC:94", "h", PIN, "ten"});
        for (var e : bad.entrySet()) {
            String[] v = e.getValue();
            SupervisionLease.Config c = SupervisionLease.parse(v[0], v[1], v[2], v[3]);
            assertThat(c.enabled()).as(e.getKey()).isTrue();
            assertThat(c.problem()).as(e.getKey()).isNotNull().doesNotContain(PIN).doesNotContain(PIN.toUpperCase());
        }
        SupervisionLease.Config ok = SupervisionLease.parse(" DYNAMIC:94 , LIVE:7 ", "pair94-cont", PIN, "900");
        assertThat(ok.problem()).isNull();
        assertThat(ok.members()).containsExactly("DYNAMIC:94", "LIVE:7");
        assertThat(ok.graceSeconds()).isEqualTo(900);
    }

    @Test
    @DisplayName("회원 ID Long 범위 — 19자리 범위 초과는 예외 없이 CONFIG_INVALID, Long 최대·94 정상, 부분 설정은 부분 설정으로 무효")
    void memberIdLongRange() {
        for (String m : new String[]{"DYNAMIC:9999999999999999999", "DYNAMIC:9223372036854775808", "DYNAMIC:94,DYNAMIC:9223372036854775808"}) {
            SupervisionLease.Config c = SupervisionLease.parse(m, "h", PIN, "900");
            assertThat(c.enabled()).as(m).isTrue();
            assertThat(c.problem()).as(m).isNotNull().doesNotContain(PIN);
            assertThat(c.members()).as(m).isEmpty();
        }
        SupervisionLease.Config max = SupervisionLease.parse("DYNAMIC:9223372036854775807", "h", PIN, "900");
        assertThat(max.problem()).isNull();
        assertThat(max.members()).containsExactly("DYNAMIC:9223372036854775807");
        SupervisionLease.Config usual = SupervisionLease.parse("DYNAMIC:94", "pair94-cont", PIN, "900");
        assertThat(usual.problem()).isNull();
        assertThat(usual.members()).containsExactly("DYNAMIC:94");
        SupervisionLease.Config partial = SupervisionLease.parse("DYNAMIC:9999999999999999999", "h", "", "");
        assertThat(partial.enabled()).isTrue();
        assertThat(partial.problem()).startsWith("부분 설정");

        SupervisionLease lease = new SupervisionLease();
        lease.configure("DYNAMIC:9999999999999999999", "h", PIN, "900");     // 기동 대역 — 초기화 예외 없이 무효 설정
        assertThat(lease.config().problem()).isNotNull();
        assertThat(lease.check("LIVE", 203L, "①-5").code()).isEqualTo(SupervisionLease.CONFIG_INVALID);
        assertThat(lease.fingerprintRule("LIVE", 203L)).isEqualTo("CONFIG_INVALID");
    }

    @Test
    @DisplayName("compose 환경변수 4줄 — 운영 compose 에 정확히 있고, 그 이름이 @Value 키(trading.supervision-lease.*)로 묶인다")
    void composeEnvNamesBind() throws Exception {
        String compose = Files.readString(Path.of("..", "docker-compose.prod.yml")).replace("\r", "");   // 작업 사본 autocrlf
        String[][] rows = {
                {"TRADING_SUPERVISIONLEASE_MEMBERS", "SUPERVISION_LEASE_MEMBERS", "trading.supervision-lease.members", "DYNAMIC:94"},
                {"TRADING_SUPERVISIONLEASE_HOLDER", "SUPERVISION_LEASE_HOLDER", "trading.supervision-lease.holder", "pair94-cont"},
                {"TRADING_SUPERVISIONLEASE_REVIEWPIN", "SUPERVISION_LEASE_REVIEW_PIN", "trading.supervision-lease.review-pin", PIN},
                {"TRADING_SUPERVISIONLEASE_SETTLEGRACESECONDS", "SUPERVISION_LEASE_SETTLE_GRACE_SECONDS",
                        "trading.supervision-lease.settle-grace-seconds", "900"}};
        Map<String, Object> env = new LinkedHashMap<>();
        for (String[] r : rows) {
            assertThat(compose).contains("      " + r[0] + ": ${" + r[1] + ":-}\n");
            env.put(r[0], r[3]);
        }
        StandardEnvironment e = new StandardEnvironment();
        e.getPropertySources().replace(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME,
                new SystemEnvironmentPropertySource(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME, env));   // 실제 기동의 환경변수 출처 이름
        ConfigurationPropertySources.attach(e);
        for (String[] r : rows) {
            assertThat(e.resolvePlaceholders("${" + r[2] + ":}")).as(r[2]).isEqualTo(r[3]);
        }
        StandardEnvironment empty = new StandardEnvironment();
        empty.getPropertySources().replace(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME,
                new SystemEnvironmentPropertySource(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME, Map.of()));
        ConfigurationPropertySources.attach(empty);
        assertThat(SupervisionLease.parse(empty.resolvePlaceholders("${trading.supervision-lease.members:}"), "", "", "").enabled()).isFalse();
    }

    @Test
    @DisplayName("기동 ID — 인스턴스(기동)마다 새 UUID, 설정 재해석으로 바뀌지 않음")
    void bootIdPerInstance() {
        SupervisionLease a = new SupervisionLease();
        SupervisionLease b = new SupervisionLease();
        String before = a.productBootId();
        a.configure("DYNAMIC:94", "h", PIN, "900");
        assertThat(a.productBootId()).isEqualTo(before).isNotEqualTo(b.productBootId())
                .matches("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$");
    }
}
