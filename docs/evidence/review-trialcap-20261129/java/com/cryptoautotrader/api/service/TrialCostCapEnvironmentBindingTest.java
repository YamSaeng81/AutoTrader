package com.cryptoautotrader.api.service;

import java.util.LinkedHashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.source.ConfigurationPropertySources;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.support.PropertySourcesPlaceholderConfigurer;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import static org.assertj.core.api.Assertions.assertThat;

class TrialCostCapEnvironmentBindingTest {
    private Map<String,Object> env() {
        Map<String,Object> m = new LinkedHashMap<>();
        m.put("TRADING_TRIALCOSTCAP_TRIALID", "review-trial");
        m.put("TRADING_TRIALCOSTCAP_CAPKRW", "50000");
        m.put("TRADING_TRIALCOSTCAP_PRIORKRW", "9954.18210375");
        m.put("TRADING_TRIALCOSTCAP_EPOCH", "2026-11-28T00:00:00+09:00");
        m.put("TRADING_TRIALCOSTCAP_FEERATE", "0.0025");
        m.put("TRADING_TRIALCOSTCAP_MEMBERS", "LIVE:215,DYNAMIC:94");
        m.put("TRADING_TRIALCOSTCAP_NONMEMBERS", "REJECT");
        return m;
    }
    private ApplicationContextRunner context(Map<String,Object> env) {
        return new ApplicationContextRunner().withInitializer(ctx -> {
            ctx.getEnvironment().getPropertySources().addFirst(new SystemEnvironmentPropertySource("systemEnvironment",env));
            ConfigurationPropertySources.attach(ctx.getEnvironment());
        }).withUserConfiguration(Config.class);
    }
    @Configuration(proxyBeanMethods=false)
    static class Config {
        @Bean static PropertySourcesPlaceholderConfigurer placeholders() { return new PropertySourcesPlaceholderConfigurer(); }
        @Bean TrialCostCap trialCostCap() { return new TrialCostCap(); }
        @Bean jakarta.persistence.EntityManagerFactory entityManagerFactory() {
            return org.mockito.Mockito.mock(jakarta.persistence.EntityManagerFactory.class);
        }
    }
    @Test void exactComposeEnvironmentNamesActivateGuard() {
        context(env()).run(ctx -> {
            assertThat(ctx).hasNotFailed();
            var c=ctx.getBean(TrialCostCap.class).config();
            assertThat(c.enabled()).isTrue(); assertThat(c.problem()).isNull();
            assertThat(c.capKrw()).isEqualByComparingTo("50000");
            assertThat(c.priorKrw()).isEqualByComparingTo("9954.18210375");
            assertThat(c.feeRate()).isEqualByComparingTo("0.0025");
            assertThat(c.liveIds()).containsExactly(215L);assertThat(c.dynamicIds()).containsExactly(94L);
            assertThat(c.rejectNonMembers()).isTrue();
        });
    }
    @Test void partialEnvironmentFailsClosed() {
        var e=env();e.remove("TRADING_TRIALCOSTCAP_MEMBERS");
        context(e).run(ctx -> {
            assertThat(ctx).hasNotFailed();var c=ctx.getBean(TrialCostCap.class).config();
            assertThat(c.enabled()).isTrue();assertThat(c.problem()).contains("members");
        });
    }
    @Test void emptyEnvironmentKeepsExistingDisabledContract() {
        context(Map.of()).run(ctx -> {
            assertThat(ctx).hasNotFailed();assertThat(ctx.getBean(TrialCostCap.class).config().enabled()).isFalse();
        });
    }
}
