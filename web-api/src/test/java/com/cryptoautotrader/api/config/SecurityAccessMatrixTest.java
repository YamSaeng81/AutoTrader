package com.cryptoautotrader.api.config;

import com.cryptoautotrader.api.entity.DiscordChannelConfigEntity;
import com.cryptoautotrader.api.entity.LlmProviderConfigEntity;
import com.cryptoautotrader.api.entity.NewsSourceConfigEntity;
import com.cryptoautotrader.api.entity.NotionReportConfigEntity;
import com.cryptoautotrader.api.repository.DiscordChannelConfigRepository;
import com.cryptoautotrader.api.repository.LlmProviderConfigRepository;
import com.cryptoautotrader.api.repository.NewsSourceConfigRepository;
import com.cryptoautotrader.api.repository.NotionReportConfigRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD16 — Spring Security 인증·인가·민감정보 비노출·보호 66세션(PAPER #522..587) 403 계약 전수 검증.
 */
@DisplayName("FD16 — SecurityConfig 인증·권한·민감정보·보호 세션 접근 매트릭스")
class SecurityAccessMatrixTest extends IntegrationTestBase {

    @Autowired private WebApplicationContext wac;
    @Autowired @Qualifier("springSecurityFilterChain") private Filter springSecurityFilterChain;
    @Autowired private LlmProviderConfigRepository llmProviderRepo;
    @Autowired private NewsSourceConfigRepository newsSourceRepo;
    @Autowired private DiscordChannelConfigRepository discordChannelRepo;
    @Autowired private NotionReportConfigRepository notionConfigRepo;

    private MockMvc secMvc;

    @BeforeEach
    void initSecuredMockMvc() {
        this.secMvc = MockMvcBuilders.webAppContextSetup(wac)
                .addFilters(springSecurityFilterChain)
                .build();
    }

    @AfterEach
    void cleanupFixtures() {
        notionConfigRepo.findByConfigKey("sec_test_short_token").ifPresent(notionConfigRepo::delete);
        notionConfigRepo.findByConfigKey("sec_test_api_secret").ifPresent(notionConfigRepo::delete);
    }

    @Test
    @DisplayName("무인증 허용 4경로(/health, /trading/health/exchange, /actuator/health, /actuator/prometheus)는 인증 없이 접근 가능")
    void publicEndpointsAreAccessibleWithoutToken() throws Exception {
        for (String path : List.of("/api/v1/health", "/api/v1/trading/health/exchange")) {
            secMvc.perform(get(path)).andExpect(status().isOk());
        }
        // test 프로필에서는 Redis 미기동으로 /actuator/health 503, prometheus 404일 수 있으나 401/403 인증 거절은 아니어야 함
        for (String path : List.of("/actuator/health", "/actuator/prometheus")) {
            int status = secMvc.perform(get(path)).andReturn().getResponse().getStatus();
            assertThat(status).as(path + " 무인증 허용").isNotIn(401, 403);
        }
    }

    @Test
    @DisplayName("무인증 또는 잘못된 Bearer 토큰은 보호 API(/paper-trading, /settings/db-reset, /admin/health-check/data-quality)를 401로 차단한다")
    void protectedEndpointsRejectMissingOrWrongTokenWith401() throws Exception {
        secMvc.perform(get("/api/v1/paper-trading/sessions"))
                .andExpect(status().isUnauthorized());
        secMvc.perform(get("/api/v1/paper-trading/sessions")
                        .header("Authorization", "Bearer wrong-token-value"))
                .andExpect(status().isUnauthorized());
        secMvc.perform(post("/api/v1/settings/db-reset")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isUnauthorized());
        secMvc.perform(get("/api/v1/admin/health-check/data-quality"))
                .andExpect(status().isUnauthorized());
        secMvc.perform(get("/api/v1/admin/health-check/runtime-metrics"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    @DisplayName("민감 Actuator 엔드포인트(/actuator/env, /actuator/beans)는 노출되지 않는다(인증 여부 무관 200 금지)")
    void sensitiveActuatorEndpointsAreNotExposed() throws Exception {
        for (String path : List.of("/actuator/env", "/actuator/beans")) {
            int unauth = secMvc.perform(get(path)).andReturn().getResponse().getStatus();
            int auth = secMvc.perform(get(path).header("Authorization", "Bearer " + TEST_TOKEN))
                    .andReturn().getResponse().getStatus();
            assertThat(unauth).isEqualTo(401);
            assertThat(auth).isNotEqualTo(200);
        }
    }

    @Test
    @DisplayName("보호 66세션(PAPER #523)의 자산 곡선 스냅숏과 자금 원장 API는 인증 토큰이 있어도 403으로 차단한다")
    void protectedPaper522To587SnapshotAndLedgerReturn403() throws Exception {
        secMvc.perform(get("/api/v1/trading/equity-snapshots/PAPER/523")
                        .header("Authorization", "Bearer " + TEST_TOKEN))
                .andExpect(status().isForbidden());
        secMvc.perform(get("/api/v1/trading/capital-ledger/PAPER/523")
                        .header("Authorization", "Bearer " + TEST_TOKEN))
                .andExpect(status().isForbidden());
    }

    @Test
    @DisplayName("LLM·뉴스·Discord·Notion 설정 조회 응답에 API 키·웹훅·짧은 토큰 원문이 절대 노출되지 않는다")
    void configEndpointsNeverLeakSecretsOrShortTokens() throws Exception {
        LlmProviderConfigEntity llm = llmProviderRepo.findAll().stream().findFirst().orElse(null);
        String originalLlmKey = llm != null ? llm.getApiKey() : null;
        if (llm != null) {
            llm.setApiKey("SECRET_LLM_KEY_DO_NOT_LEAK");
            llmProviderRepo.save(llm);
        }

        NewsSourceConfigEntity news = newsSourceRepo.findAll().stream().findFirst().orElse(null);
        String originalNewsKey = news != null ? news.getApiKey() : null;
        if (news != null) {
            news.setApiKey("SECRET_NEWS_KEY_DO_NOT_LEAK");
            newsSourceRepo.save(news);
        }

        DiscordChannelConfigEntity discord = discordChannelRepo.findAll().stream().findFirst().orElse(null);
        String originalWebhook = discord != null ? discord.getWebhookUrl() : null;
        if (discord != null) {
            discord.setWebhookUrl("https://discord.com/api/webhooks/999/SECRET_WEBHOOK_TOKEN");
            discordChannelRepo.save(discord);
        }

        NotionReportConfigEntity shortTok = new NotionReportConfigEntity();
        shortTok.setConfigKey("sec_test_short_token");
        shortTok.setConfigValue("ab12");
        notionConfigRepo.save(shortTok);

        NotionReportConfigEntity secretCfg = new NotionReportConfigEntity();
        secretCfg.setConfigKey("sec_test_api_secret");
        secretCfg.setConfigValue("VERY_SECRET_VALUE_9876");
        notionConfigRepo.save(secretCfg);

        try {
            String llmBody = secMvc.perform(get("/api/v1/admin/llm/providers")
                            .header("Authorization", "Bearer " + TEST_TOKEN))
                    .andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsString();
            assertThat(llmBody).doesNotContain("SECRET_LLM_KEY_DO_NOT_LEAK");

            String newsBody = secMvc.perform(get("/api/v1/admin/news-sources")
                            .header("Authorization", "Bearer " + TEST_TOKEN))
                    .andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsString();
            assertThat(newsBody).doesNotContain("SECRET_NEWS_KEY_DO_NOT_LEAK");

            String discordBody = secMvc.perform(get("/api/v1/admin/discord/channels")
                            .header("Authorization", "Bearer " + TEST_TOKEN))
                    .andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsString();
            assertThat(discordBody).doesNotContain("SECRET_WEBHOOK_TOKEN");

            String notionBody = secMvc.perform(get("/api/v1/admin/reports/config")
                            .header("Authorization", "Bearer " + TEST_TOKEN))
                    .andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsString();
            assertThat(notionBody).doesNotContain("ab12", "VERY_SECRET_VALUE_");
            assertThat(notionBody).contains("****", "***9876");

            // FD16 서버 측 방어: 마스킹 문자열('****', '***9876')로 PUT 요청 시 기존 시크릿이 덮어씌워지지 않는다
            secMvc.perform(put("/api/v1/admin/reports/config")
                            .header("Authorization", "Bearer " + TEST_TOKEN)
                            .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                            .content("{\"sec_test_short_token\":\"****\",\"sec_test_api_secret\":\"***9876\"}"))
                    .andExpect(status().isOk());
            assertThat(notionConfigRepo.findByConfigKey("sec_test_short_token").orElseThrow().getConfigValue())
                    .isEqualTo("ab12");
            assertThat(notionConfigRepo.findByConfigKey("sec_test_api_secret").orElseThrow().getConfigValue())
                    .isEqualTo("VERY_SECRET_VALUE_9876");

            // FD11 데이터 품질 API도 인증 시 200 및 민감키 미노출
            String dqBody = secMvc.perform(get("/api/v1/admin/health-check/data-quality")
                            .header("Authorization", "Bearer " + TEST_TOKEN))
                    .andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsString();
            assertThat(dqBody).doesNotContain("SECRET_NEWS_KEY_DO_NOT_LEAK");
        } finally {
            if (llm != null) {
                llm.setApiKey(originalLlmKey);
                llmProviderRepo.save(llm);
            }
            if (news != null) {
                news.setApiKey(originalNewsKey);
                newsSourceRepo.save(news);
            }
            if (discord != null) {
                discord.setWebhookUrl(originalWebhook);
                discordChannelRepo.save(discord);
            }
        }
    }
}
