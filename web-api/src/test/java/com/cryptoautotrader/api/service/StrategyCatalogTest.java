package com.cryptoautotrader.api.service;

import com.cryptoautotrader.core.selector.CompositePresets;
import com.cryptoautotrader.strategy.StrategyRegistry;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link StrategyCatalog}와 {@link StrategyRegistry} 간 1:1 정합성 가드 테스트.
 *
 * <p>전략을 레지스트리에 추가하거나 제거할 때 카탈로그 갱신을 빠뜨려 UI에서 SKELETON으로
 * 숨겨지거나(과거 DAILY_SMA20 누락 버그) 미등록 전략이 남는 회귀를 빌드 단계에서 즉시 차단한다.</p>
 */
@DisplayName("StrategyCatalog — 레지스트리 1:1 정합성 및 4-티어 분류 검증")
class StrategyCatalogTest {

    @BeforeAll
    static void registerPresets() {
        CompositePresets.ensureRegistered();
    }

    @Test
    @DisplayName("StrategyRegistry 운영 등록 전체(27종)와 StrategyCatalog 구현(implemented=true) 키가 정확히 1:1 일치한다")
    void registryAndCatalogKeysMatchExactly() {
        // 동일 JVM의 다른 테스트가 등록하고 해제하지 않은 테스트 전용 프로브 전략을 제외한다.
        Set<String> registered = new java.util.TreeSet<>();
        StrategyRegistry.getAll().forEach((name, strategy) -> {
            String topClass = strategy.getClass().getName().split("\\$")[0];
            boolean isTestProbe = topClass.endsWith("Test")
                    || topClass.endsWith("Runner")
                    || name.endsWith("_ALWAYS_BUY")
                    || name.endsWith("_PROBE");
            if (!isTestProbe) {
                registered.add(name);
            }
        });
        Set<String> implementedInCatalog = StrategyCatalog.all().values().stream()
                .filter(StrategyCatalog.Entry::implemented)
                .map(StrategyCatalog.Entry::name)
                .collect(java.util.stream.Collectors.toSet());
        Set<String> retiredCompatOnly = StrategyCatalog.all().values().stream()
                .filter(e -> !e.implemented())
                .map(StrategyCatalog.Entry::name)
                .collect(java.util.stream.Collectors.toSet());

        assertThat(implementedInCatalog)
                .as("StrategyRegistry(운영 전략)와 StrategyCatalog(implemented=true) 집합이 일치해야 한다")
                .containsExactlyInAnyOrderElementsOf(registered);
        assertThat(registered).hasSize(27);
        assertThat(retiredCompatOnly).containsExactly("COMPOSITE_MTF_BTC_STRICT");
    }

    @Test
    @DisplayName("핵심 TRADABLE 전략 12종(H4_TREND_EXPANSION·SELECTOR_TREND_OR_CASH 포함)·내부 부품 10종·보존 숨김 6종 티어 수량이 정확하다")
    void visibilityTierCounts() {
        long tradable = StrategyCatalog.all().values().stream()
                .filter(e -> e.visibility() == StrategyCatalog.Visibility.TRADABLE).count();
        long componentOnly = StrategyCatalog.all().values().stream()
                .filter(e -> e.visibility() == StrategyCatalog.Visibility.COMPONENT_ONLY).count();
        long legacyHidden = StrategyCatalog.all().values().stream()
                .filter(e -> e.visibility() == StrategyCatalog.Visibility.LEGACY_HIDDEN).count();

        assertThat(tradable).isEqualTo(12);
        assertThat(componentOnly).isEqualTo(10);
        assertThat(legacyHidden).isEqualTo(6);
    }

    @Test
    @DisplayName("폐기된 6종은 레지스트리와 카탈로그 양쪽에서 제거되었다")
    void retiredStrategiesAreAbsent() {
        for (String retired : new String[]{
                "STOCHASTIC_RSI", "MACD_STOCH_BB", "FAIR_VALUE_GAP",
                "COMPOSITE", "COMPOSITE_ETH", "COMPOSITE_BREAKOUT_ICHIMOKU"}) {
            assertThat(StrategyRegistry.getAll()).doesNotContainKey(retired);
            assertThat(StrategyCatalog.find(retired)).isEmpty();
        }
    }

    @Test
    @DisplayName("DAILY_SMA20은 TRADABLE·AVAILABLE·ENABLED·H1 전용으로 등재되어 있다")
    void dailySma20CatalogEntryIsComplete() {
        StrategyCatalog.Entry entry = StrategyCatalog.find("DAILY_SMA20").orElseThrow();
        assertThat(entry.visibility()).isEqualTo(StrategyCatalog.Visibility.TRADABLE);
        assertThat(entry.implemented()).isTrue();
        assertThat(entry.readiness()).isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.ENABLED);
        assertThat(entry.allowedTimeframes()).containsExactly("H1");
    }
}
