package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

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
