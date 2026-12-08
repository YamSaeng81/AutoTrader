package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.dto.UpbitCandleResponse;
import java.math.BigDecimal;
import java.time.*;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

/** Full application JpaTransactionManager and real repository: cache errors must not erase business writes. */
class MarketDataCacheJpaBoundaryTest extends IntegrationTestBase {
    @Autowired MarketDataSyncService sync;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager tm;
    @MockBean UpbitRestClient rest;
    @Test void badCacheCoinCannotRollBackJpaBusinessTransaction() throws Exception {
        jdbc.execute("CREATE TABLE IF NOT EXISTS cache_jpa_business_marker(id INT PRIMARY KEY)");
        jdbc.execute("DELETE FROM cache_jpa_business_marker");
        jdbc.update("DELETE FROM market_data_cache WHERE coin_pair='KRW-JPAFAIL'");
        var r=new UpbitCandleResponse();r.setCandleDateTimeUtc(LocalDateTime.now(ZoneOffset.UTC).minusHours(1).withNano(0).toString());
        r.setOpeningPrice(BigDecimal.ONE);r.setHighPrice(BigDecimal.ONE);r.setLowPrice(BigDecimal.ONE);
        r.setTradePrice(null);r.setCandleAccTradeVolume(BigDecimal.ONE);
        when(rest.getCandles(eq("KRW-JPAFAIL"),anyString(),anyInt(),any(),anyInt())).thenReturn(List.of(r),List.of());
        try {
            assertDoesNotThrow(()->new TransactionTemplate(tm).executeWithoutResult(st->{
                jdbc.update("INSERT INTO cache_jpa_business_marker VALUES (1)");
                assertThrows(DataAccessException.class,()->sync.fetchWithCache("KRW-JPAFAIL","H1",500));
                assertFalse(st.isRollbackOnly());jdbc.update("INSERT INTO cache_jpa_business_marker VALUES (2)");
            }));
            assertEquals(2,jdbc.queryForObject("SELECT count(*) FROM cache_jpa_business_marker",Integer.class));
            assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM market_data_cache WHERE coin_pair='KRW-JPAFAIL'",Integer.class));
        } finally {jdbc.execute("DELETE FROM cache_jpa_business_marker");}
    }
}
