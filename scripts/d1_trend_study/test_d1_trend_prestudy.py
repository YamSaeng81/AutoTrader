"""사전 등록된 D1 체결, 평가, 데이터 경계를 합성 일봉으로 검증한다."""

from __future__ import annotations

import gzip
import json
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import NoReturn
from urllib.error import HTTPError

import pytest

from scripts.d1_trend_study.collect_d1_candles import (
    DEV, HOLDOUT, MARKETS, Candle, Window, cache_path, fetch_market, read_cache,
    resolve_window, write_cache,
)
from scripts.d1_trend_study.evaluate_d1_trend_prestudy import (
    BASE_COST, STRESS_COST, Simulation, Trade, calculate_indicators, coverage,
    evaluate, evaluate_from_cache, max_drawdown, performance_gates, simulate,
    yearly_summary,
)

ORIGIN = date(2020, 11, 8)
BTC, ETH = MARKETS[:2]


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """합성 테스트에서 실제 업비트 HTTP 호출이 발생하면 즉시 실패시킨다."""

    def reject_request(*args: object, **kwargs: object) -> NoReturn:
        """수집기의 실제 HTTP 호출을 차단한다."""
        raise AssertionError("합성 테스트 중 네트워크 호출이 발생했습니다.")

    monkeypatch.setattr("scripts.d1_trend_study.collect_d1_candles.urlopen", reject_request)


def day(index: int) -> date:
    """합성 봉 번호를 UTC 날짜로 변환한다."""
    return ORIGIN + timedelta(days=index)


def window(end: int) -> Window:
    """55번째 봉부터 신호를 허용하는 짧은 평가 구간을 만든다."""
    return Window("dev", ORIGIN, day(54), day(end))


def bars(
    end: int, changes: Mapping[int, tuple[float, float]], *,
    missing: tuple[int, ...] = (), spread: float = 1.0,
) -> list[Candle]:
    """지정한 날짜에만 시가와 종가를 변경한 합성 봉을 만든다."""
    candles: list[Candle] = []
    for i in range(end + 1):
        if i not in missing:
            opening, close = changes.get(i, (100.0, 100.0))
            candles.append(Candle(
                day(i), opening, max(opening, close) + spread,
                min(opening, close) - spread, close,
            ))
    return candles


def test_breakout_fills_next_open_and_first_eligible_signal_is_55th_close() -> None:
    """54개 봉에서는 진입할 수 없고 55번째 종가 신호는 다음 시가에만 체결한다."""
    candles = bars(56, {53: (100, 101), 54: (99, 103), 55: (116, 104)})
    indicators = calculate_indicators(candles)
    assert day(53) not in indicators
    assert indicators[day(54)].hh20 == 101
    assert indicators[day(54)].sma50 == pytest.approx((48 * 100 + 101 + 103) / 50)
    result = simulate(window(55), {BTC: candles}, BASE_COST)
    position = result.positions[BTC]
    assert result.equity[day(54)] == 1.0
    assert position.entry_day == day(55)
    assert position.entry_open == 116
    assert position.highest_close == 104
    assert result.equity[day(55)] == pytest.approx(
        1 - position.allocation + position.quantity * 104
    )
    assert result.trades == []


def test_entry_day_cannot_trigger_exit() -> None:
    """진입 당일 신저가는 무시하며 다음 봉 마감부터 청산 신호를 허용한다."""
    candles = bars(57, {54: (100, 105), 55: (105, 95), 56: (95, 94), 57: (92, 93)})
    result = simulate(window(57), {BTC: candles}, BASE_COST)
    trade, = result.trades
    assert trade.entry_day == day(55)
    assert trade.exit_signal_day == day(56)
    assert trade.exit_day == day(57)
    assert trade.exit_open == 92


@pytest.mark.parametrize(
    ("changes", "spread", "reason"),
    [
        ({54: (100, 105), 55: (106, 110), 56: (111, 120), 57: (120, 107)}, 1.0, "CHANDELIER"),
        ({54: (100, 105), 55: (105, 101), 56: (101, 100), 57: (100, 99)}, 10.0, "LL10"),
    ],
)
def test_exit_rules_independently(
    changes: dict[int, tuple[float, float]], spread: float, reason: str,
) -> None:
    """두 청산 규칙이 각각 단독으로 다음 시가 청산을 일으키는지 확인한다."""
    candles = bars(58, changes | {58: (89, 101)}, spread=spread)
    result = simulate(window(58), {BTC: candles}, BASE_COST)
    trade, = result.trades
    assert trade.exit_reason == reason
    assert trade.exit_signal_day == day(57)
    assert trade.exit_open == 89


def test_exit_proceeds_fund_entries_in_market_order() -> None:
    """시가 청산 대금을 먼저 회수하며 고정 순서에 따라 2% 미만 주문을 스킵한다."""
    prices = {
        market: bars(57, {54: (100, 101), 55: (101, 101)})
        for market in MARKETS[:6]
    }
    prices[BTC] = bars(57, {54: (100, 101), 55: (101, 101), 56: (101, 90), 57: (101, 101)})
    for market in reversed(MARKETS[6:]):
        prices[market] = bars(57, {56: (100, 101), 57: (103, 103)})
    result = simulate(window(57), prices, BASE_COST)
    trade, = result.trades
    assert trade.market == BTC
    assert result.positions[MARKETS[6]].allocation == pytest.approx(result.equity[day(56)] * 0.15)
    assert result.positions[MARKETS[7]].allocation < result.positions[MARKETS[6]].allocation
    assert all(market not in result.positions for market in MARKETS[8:])
    assert result.small_entries_skipped == 2


def test_missing_bars_cancel_entry_and_delay_exit() -> None:
    """누락 시가에서 진입을 취소하고 예정 청산은 최초 관측 시가에 체결한다."""
    prices = {
        BTC: bars(59, {54: (100, 105)}, missing=(55,)),
        ETH: bars(59, {54: (100, 105), 55: (105, 104), 56: (103, 90), 59: (81, 100)}, missing=(57, 58)),
    }
    result = simulate(window(59), prices, BASE_COST)
    trade, = result.trades
    assert result.cancelled_entries == result.delayed_exits == 1
    assert trade.market == ETH
    assert trade.exit_signal_day == day(56)
    assert trade.exit_day == day(59)
    assert trade.exit_open == 81
    assert BTC not in result.positions
    assert result.equity[day(56)] == result.equity[day(57)] == result.equity[day(58)]


def test_round_trip_costs_reduce_proceeds_independently() -> None:
    """기본 및 스트레스 비용을 매수와 매도에 각각 적용한다."""
    prices = {BTC: bars(57, {54: (100, 105), 55: (105, 103), 56: (103, 90), 57: (105, 101)})}
    base, = simulate(window(57), prices, BASE_COST).trades
    stress, = simulate(window(57), prices, STRESS_COST).trades
    assert base.net_pnl / base.allocation == pytest.approx((1 - 0.0015) ** 2 - 1)
    assert stress.net_pnl / stress.allocation == pytest.approx((1 - 0.0025) ** 2 - 1)
    assert stress.net_pnl < base.net_pnl < 0


def test_excluded_market_and_standalone_2022_drawdown() -> None:
    """최고 기여 종목을 제거하고 2022년 시작 시점부터 낙폭을 다시 계산한다."""
    trades = [
        Trade(market, day(55), 100, day(56), day(57), 100, "LL10", .15, pnl)
        for market, pnl in [(BTC, .2), (ETH, .06), (ETH, -.05)]
    ]
    equity = {
        date(2021, 10, 1): 2.0, date(2021, 12, 31): 1.2,
        date(2022, 1, 1): 1.0, date(2022, 2, 1): 1.1,
    }
    result = Simulation(equity, trades, {}, 0, 0, 0)
    assert yearly_summary(result)["2022"]["mdd"] == pytest.approx(1 - 1 / 1.2)
    assert max_drawdown(list(equity.values()), 1.0) == 0.5
    dev = performance_gates(DEV, result, result)
    assert dev["without_top_market"] == {
        "excluded_market": BTC, "net_pnl": pytest.approx(.01), "net_pf": pytest.approx(1.2),
    }
    assert dev["checks"]["without_top_market"] is True
    assert dev["checks"]["mdd_2022"] is True
    holdout = performance_gates(HOLDOUT, result, result)
    assert "mdd_2022" not in holdout["checks"]
    assert holdout["minimum_completed_trades"] == 25


def test_dev_pagination_and_cache_exclude_holdout(tmp_path: Path) -> None:
    """개발 요청과 캐시를 2024년 종료로 제한하며 중복과 미래 봉을 제거한다."""
    end = Candle(DEV.end, 100, 101, 99, 100)
    future = Candle(HOLDOUT.start, 100, 101, 99, 100)
    earlier = Candle(DEV.end - timedelta(days=2), 100, 101, 99, 100)
    cursors: list[str] = []

    def fake_fetch(market: str, cursor: str) -> object:
        """역방향 페이지에 미래 봉과 날짜 중복을 섞어 반환한다."""
        assert market == BTC
        cursors.append(cursor)
        pages = [[future, end, end], [end, earlier], []]
        return [
            {"candle_date_time_utc": f"{bar.day}T00:00:00", "opening_price": 100,
             "high_price": 101, "low_price": 99, "trade_price": 100}
            for bar in pages[len(cursors) - 1]
        ]

    sleeps: list[float] = []
    collected = fetch_market(BTC, DEV, fake_fetch, sleeps.append)
    assert cursors == ["2025-01-01T00:00:00Z", "2024-12-31T00:00:00Z", "2024-12-29T00:00:00Z"]
    path = cache_path(tmp_path, BTC, DEV)
    write_cache(path, collected)
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        assert [row["day"] for row in json.load(stream)] == ["2024-12-29", "2024-12-31"]
    write_cache(path, [end, future])
    assert read_cache(path, DEV) == [end]
    cache_path(tmp_path, BTC, HOLDOUT).write_bytes(b"unreadable holdout sentinel")
    assert evaluate_from_cache(DEV, tmp_path)["decision"] == "DATA_INELIGIBLE"
    with pytest.raises(ValueError):
        resolve_window("holdout", False)


def test_retry_uses_backoff_without_network() -> None:
    """429와 타임아웃 후 같은 커서를 재시도하고 요청 간 대기를 유지한다."""
    calls: list[str] = []
    sleeps: list[float] = []

    def fake_fetch(market: str, cursor: str) -> object:
        """동일 요청에 일시 오류를 두 번 반환한 뒤 빈 페이지를 반환한다."""
        assert market == BTC
        calls.append(cursor)
        if len(calls) == 1:
            raise HTTPError("https://example.invalid", 429, "rate limited", None, None)
        if len(calls) == 2:
            raise TimeoutError
        return []

    assert fetch_market(BTC, DEV, fake_fetch, sleeps.append) == []
    assert calls == ["2025-01-01T00:00:00Z"] * 3
    assert sleeps == [0.2, 1.0, 0.2, 2.0, 0.2]


def test_coverage_and_terminal_mark_to_market() -> None:
    """전체 종목 적격성을 확인하고 미청산 손익을 에쿼티에 포함한다."""
    study = window(56)
    flat = bars(56, {})
    prices = {market: flat for market in MARKETS}
    prices[BTC] = bars(56, {54: (100, 105), 55: (105, 104), 56: (104, 110)})
    assert all(ratio == 1 for ratio in coverage(study, prices).values())
    report = evaluate(study, prices)
    assert report["decision"] == "DROP_DEV"
    base = report["base"]
    assert base["completed_trades"] == 0
    assert base["open_positions_at_end"][BTC]["market_value"] > .15
    assert base["net_return"] > 0
    prices[MARKETS[-1]] = bars(56, {}, missing=(55,))
    assert evaluate(study, prices)["decision"] == "DATA_INELIGIBLE"
    prices[MARKETS[-1]] = flat
    prices[ETH] = bars(56, {}, missing=(56,))
    assert evaluate(study, prices)["data_eligibility"]["btc_eth_passed"] is False

