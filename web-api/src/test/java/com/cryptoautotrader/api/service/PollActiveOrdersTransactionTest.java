package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.TradeLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.dto.OrderResponse;
import com.zaxxer.hikari.HikariDataSource;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import javax.sql.DataSource;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.when;

/** B1: 실제 H2 커밋과 Hikari 점유를 거래소 대역 호출 시점에서 검증한다. */
class PollActiveOrdersTransactionTest extends IntegrationTestBase {
    @Autowired OrderExecutionEngine engine;
    @Autowired OrderRepository orders;
    @Autowired PlatformTransactionManager txManager;
    @Autowired DataSource dataSource;
    @SpyBean TradeLogRepository logs;
    @MockBean UpbitOrderClient exchange;
    @MockBean UpbitRestClient rest;
    private final List<Long> ids = new ArrayList<>();

    @AfterEach
    void cleanup() {
        logs.findAll().stream().filter(l -> ids.contains(l.getOrderId())).forEach(logs::delete);
        ids.forEach(orders::deleteById);
    }

    private OrderEntity order(String state) {
        OrderEntity order = orders.save(OrderEntity.builder().coinPair("KRW-BTC").side("SELL")
                .orderType("LIMIT").quantity(BigDecimal.ONE).state(state)
                .exchangeOrderId("b1-" + ids.size()).clientOrderId("b1-client-" + ids.size())
                .submittedAt(Instant.now()).build());
        ids.add(order.getId());
        return order;
    }

    private OrderResponse cancelled(String uuid) {
        OrderResponse response = new OrderResponse();
        response.setUuid(uuid);
        response.setState("cancel");
        response.setExecutedVolume(BigDecimal.ZERO);
        return response;
    }

    private void assertNoConnectionDuringHttp() throws Exception {
        assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isFalse();
        assertThat(dataSource.unwrap(HikariDataSource.class).getHikariPoolMXBean().getActiveConnections()).isZero();
    }

    @Test
    void httpDoesNotHoldTransactionOrConnection() throws Exception {
        OrderEntity order = order("SUBMITTED");
        when(exchange.getOrder(anyString())).thenAnswer(call -> {
            assertNoConnectionDuringHttp();
            return cancelled(call.getArgument(0));
        });
        engine.pollActiveOrders();
        assertThat(orders.findById(order.getId()).orElseThrow().getState()).isEqualTo("CANCELLED");
    }

    @Test
    void failedOrderDoesNotRollbackOtherOrders() throws Exception {
        OrderEntity first = order("SUBMITTED");
        OrderEntity broken = order("SUBMITTED");
        OrderEntity last = order("SUBMITTED");
        when(exchange.getOrder(anyString())).thenAnswer(call -> cancelled(call.getArgument(0)));
        doThrow(new IllegalStateException("B1 반영 중 실패 대역")).when(logs)
                .save(argThat(log -> log != null && broken.getId().equals(log.getOrderId())));
        engine.pollActiveOrders();
        assertThat(orders.findById(first.getId()).orElseThrow().getState()).isEqualTo("CANCELLED");
        assertThat(orders.findById(broken.getId()).orElseThrow().getState()).isEqualTo("SUBMITTED");
        assertThat(orders.findById(last.getId()).orElseThrow().getState()).isEqualTo("CANCELLED");
    }

    @Test
    void terminalCommitDuringHttpIsNotOverwritten() throws Exception {
        OrderEntity order = order("SUBMITTED");
        when(exchange.getOrder(anyString())).thenAnswer(call -> {
            assertNoConnectionDuringHttp();
            new TransactionTemplate(txManager).executeWithoutResult(st -> {
                OrderEntity fresh = orders.findByIdForUpdate(order.getId()).orElseThrow();
                fresh.setState("FILLED");
                fresh.setFilledQuantity(BigDecimal.ONE);
                orders.save(fresh);
            });
            return cancelled(call.getArgument(0));
        });
        engine.pollActiveOrders();
        OrderEntity after = orders.findById(order.getId()).orElseThrow();
        assertThat(after.getState()).isEqualTo("FILLED");
        assertThat(after.getFilledQuantity()).isEqualByComparingTo(BigDecimal.ONE);
    }

    @Test
    void identifierLookupDoesNotHoldConnection() throws Exception {
        OrderEntity order = order("UNKNOWN");
        order.setExchangeOrderId(null);
        orders.save(order);
        when(exchange.getOrderByIdentifier(anyString())).thenAnswer(call -> {
            assertNoConnectionDuringHttp();
            return null;
        });
        engine.pollActiveOrders();
        assertThat(orders.findById(order.getId()).orElseThrow().getState()).isEqualTo("UNKNOWN");
        assertThat(orders.findById(order.getId()).orElseThrow().getUnknownProbeCount()).isEqualTo(1);
    }

    @Test
    void timeoutLookupDoesNotHoldConnection() throws Exception {
        OrderEntity order = order("SUBMITTED");
        order.setSubmittedAt(Instant.now().minusSeconds(360));
        orders.save(order);
        when(exchange.getOrder(anyString())).thenAnswer(call -> {
            assertNoConnectionDuringHttp();
            return cancelled(call.getArgument(0));
        });
        engine.pollActiveOrders();
        assertThat(orders.findById(order.getId()).orElseThrow().getState()).isEqualTo("CANCELLED");
    }

    @Test
    void partialFillCommittedDuringHttpDoesNotRegress() throws Exception {
        OrderEntity order = order("SUBMITTED");
        when(exchange.getOrder(anyString())).thenAnswer(call -> {
            new TransactionTemplate(txManager).executeWithoutResult(st -> {
                OrderEntity fresh = orders.findByIdForUpdate(order.getId()).orElseThrow();
                fresh.setState("PARTIAL_FILLED");
                fresh.setFilledQuantity(new BigDecimal("0.5"));
                orders.save(fresh);
            });
            OrderResponse response = new OrderResponse();
            response.setState("wait");
            response.setExecutedVolume(BigDecimal.ZERO);
            return response;
        });
        engine.pollActiveOrders();
        OrderEntity after = orders.findById(order.getId()).orElseThrow();
        assertThat(after.getState()).isEqualTo("PARTIAL_FILLED");
        assertThat(after.getFilledQuantity()).isEqualByComparingTo("0.5");
    }
}
