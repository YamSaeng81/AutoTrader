package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.*;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.dto.UpbitCandleResponse;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import javax.sql.DataSource;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.*;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.*;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.*;
import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.transaction.support.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

/** Actual Spring proxies and JDBC writes; only exchange and cache-read repository are mocked. */
@SpringJUnitConfig(MarketDataCacheTransactionBoundaryTest.Config.class)
class MarketDataCacheTransactionBoundaryTest {
    @Configuration @EnableTransactionManagement
    static class Config {
        @Bean DataSource dataSource() {
            String pg=System.getenv("CACHE_TEST_PG_URL");
            return new DriverManagerDataSource(pg==null?"jdbc:h2:mem:cache_boundary;DB_CLOSE_DELAY=-1":pg,pg==null?"sa":"postgres", "");
        }
        @Bean JdbcTemplate jdbc(DataSource d) {return new JdbcTemplate(d);}
        @Bean PlatformTransactionManager transactionManager(DataSource d) {return new DataSourceTransactionManager(d);}
        @Bean MarketDataUpsertService upsert(JdbcTemplate j) {return new MarketDataUpsertService(j);}
        @Bean MarketDataCacheRepository repository() {return mock(MarketDataCacheRepository.class);}
        @Bean UpbitRestClient rest() {return mock(UpbitRestClient.class);}
        @Bean MarketDataSyncService sync(MarketDataUpsertService u, MarketDataCacheRepository r, UpbitRestClient rest) {
            MarketDataSyncService s = new MarketDataSyncService(mock(VirtualBalanceRepository.class),u,r,mock(LiveTradingSessionRepository.class));
            ReflectionTestUtils.setField(s,"upbitRestClient",rest);return s;
        }
    }
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager tm;
    @Autowired MarketDataSyncService sync;
    @Autowired MarketDataUpsertService upsert;
    @Autowired MarketDataCacheRepository repo;
    @Autowired UpbitRestClient rest;
    @BeforeEach void setup() throws Exception {
        reset(repo,rest);
        jdbc.execute("DROP TABLE IF EXISTS market_data_cache");
        jdbc.execute("CREATE TABLE market_data_cache(time TIMESTAMP,coin_pair VARCHAR(20),timeframe VARCHAR(10),open NUMERIC(20,8) NOT NULL,high NUMERIC(20,8) NOT NULL,low NUMERIC(20,8) NOT NULL,close NUMERIC(20,8) NOT NULL,volume NUMERIC(20,8) NOT NULL,PRIMARY KEY(time,coin_pair,timeframe))");
        var migration=getClass().getResourceAsStream("/db/migration/V98__market_data_cache_volume_capacity.sql");
        if(migration!=null) {try(migration) {jdbc.execute(new String(migration.readAllBytes(),java.nio.charset.StandardCharsets.UTF_8));}}
        jdbc.execute("CREATE TABLE IF NOT EXISTS cache_business_marker(id INT PRIMARY KEY)");
        jdbc.execute("DELETE FROM cache_business_marker");
    }
    MarketDataCacheEntity row(int i, String close, String volume) {
        return MarketDataCacheEntity.builder().time(Instant.parse("2026-12-07T10:00:00Z").minusSeconds(i*3600L))
            .coinPair("KRW-XEC").timeframe("H1").open(new BigDecimal("0.014"))
            .high(new BigDecimal("0.015")).low(new BigDecimal("0.013"))
            .close(close==null?null:new BigDecimal(close)).volume(new BigDecimal(volume)).build();
    }
    UpbitCandleResponse response(boolean valid) {
        var r=new UpbitCandleResponse();r.setCandleDateTimeUtc(java.time.LocalDateTime.now(java.time.ZoneOffset.UTC).minusHours(1).withNano(0).toString());
        r.setOpeningPrice(BigDecimal.ONE);r.setHighPrice(BigDecimal.ONE);r.setLowPrice(BigDecimal.ONE);
        r.setTradePrice(valid?BigDecimal.ONE:null);r.setCandleAccTradeVolume(BigDecimal.ONE);return r;
    }
    @Test void full497RowBatchStoresLargeVolumeWithoutTruncation() {
        var rows=new ArrayList<MarketDataCacheEntity>();
        for(int i=0;i<497;i++)rows.add(row(i,"0.014",i==200?"1000000000000.12345678":"123.00000001"));
        assertEquals(497,upsert.upsert("KRW-XEC","H1",rows));
        assertEquals(497,jdbc.queryForObject("SELECT count(*) FROM market_data_cache",Integer.class));
        assertEquals(0,new BigDecimal("1000000000000.12345678").compareTo(jdbc.queryForObject("SELECT max(volume) FROM market_data_cache",BigDecimal.class)));
    }
    @Test void cacheFailureThroughFullFetchProxyDoesNotPoisonBusinessAndNextCoin() throws Exception {
        when(rest.getCandles(eq("KRW-BAD"),anyString(),anyInt(),any(),anyInt())).thenReturn(List.of(response(false)),List.of());
        when(rest.getCandles(eq("KRW-GOOD"),anyString(),anyInt(),any(),anyInt())).thenReturn(List.of(response(true)),List.of());
        assertDoesNotThrow(()->new TransactionTemplate(tm).executeWithoutResult(st->{
            jdbc.update("INSERT INTO cache_business_marker VALUES (1)");
            assertThrows(DataAccessException.class,()->sync.fetchWithCache("KRW-BAD","H1",500));
            assertEquals(1,sync.fetchWithCache("KRW-GOOD","H1",500).size());
            assertFalse(st.isRollbackOnly());jdbc.update("INSERT INTO cache_business_marker VALUES (2)");
        }));
        assertEquals(2,jdbc.queryForObject("SELECT count(*) FROM cache_business_marker",Integer.class));
        assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM market_data_cache WHERE coin_pair='KRW-BAD'",Integer.class));
        assertEquals(1,jdbc.queryForObject("SELECT count(*) FROM market_data_cache WHERE coin_pair='KRW-GOOD'",Integer.class));
    }
    @Test void repositoryFailureThroughFetchProxyDoesNotMarkOuterRollbackOnly() {
        when(repo.findMaxTime("KRW-READFAIL","H1")).thenThrow(new DataAccessResourceFailureException("test read failure"));
        assertDoesNotThrow(()->new TransactionTemplate(tm).executeWithoutResult(st->{
            jdbc.update("INSERT INTO cache_business_marker VALUES (1)");
            assertThrows(DataAccessException.class,()->sync.fetchWithCache("KRW-READFAIL","H1",500));
            assertFalse(st.isRollbackOnly());jdbc.update("INSERT INTO cache_business_marker VALUES (2)");
        }));
        assertEquals(2,jdbc.queryForObject("SELECT count(*) FROM cache_business_marker",Integer.class));
    }
    @Test void restCollectionDoesNotRunInsideBusinessTransaction() throws Exception {
        when(rest.getCandles(anyString(),anyString(),anyInt(),any(),anyInt())).thenAnswer(i->{
            assertFalse(TransactionSynchronizationManager.isActualTransactionActive());return List.of();
        });
        new TransactionTemplate(tm).executeWithoutResult(st->{sync.fetchWithCache("KRW-REST","H1",500);assertTrue(TransactionSynchronizationManager.isActualTransactionActive());});
    }
    @Test void committedCacheIsIndependentOfLaterBusinessRollback() {
        new TransactionTemplate(tm).executeWithoutResult(st->{
            jdbc.update("INSERT INTO cache_business_marker VALUES (1)");
            upsert.upsert("KRW-XEC","H1",List.of(row(0,"0.014","123")));st.setRollbackOnly();
        });
        assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM cache_business_marker",Integer.class));
        assertEquals(1,jdbc.queryForObject("SELECT count(*) FROM market_data_cache",Integer.class));
    }
}
