"""합성 데이터만으로 패닉 반등 사전 등록 규칙을 검증한다."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

import collect_alpha5_candles as c
import evaluate_alpha5_panic as e


@pytest.fixture(autouse=True)
def forbid_network() -> Iterator[None]:
    """테스트 전체에서 실제 API 호출을 차단한다."""
    with patch.object(c, "urlopen", side_effect=AssertionError("외부 통신 금지")):
        yield


def bar(day: date, close: float, opening: float | None = None) -> c.Candle:
    """유효한 합성 OHLC 봉을 생성한다."""
    op = close if opening is None else opening
    return c.Candle(day, op, max(close, op)+1, min(close, op)-1, close)


def position() -> e.Position:
    """고정 진입 ATR과 가격을 가진 테스트 포지션을 만든다."""
    day = date(2021, 1, 1)
    return e.Position(day, 100, 0.2, 0.002, 2, 0, 100, day)


@pytest.mark.parametrize("changes,expected", [([0, 0], 100), ([1, 2], 100), ([-1, -2], 0), ([1, -9], 10), ([1, -19], 5)])
def test_rsi_boundaries(changes: list[float], expected: float) -> None:
    """평탄·상승·하락 및 RSI10 경계를 검증한다."""
    assert e.rsi2(changes) == pytest.approx(expected)


def test_entry_boundaries() -> None:
    """RSI 엄격 부등식과 급락·장기 추세 필터 경계를 검증한다."""
    assert e.entry_signal(90, e.Indicators(0, 5, 95, 100, 100))
    assert not e.entry_signal(90, e.Indicators(10, 5, 95, 100, 100))
    assert not e.entry_signal(90.01, e.Indicators(0, 5, 95, 100, 100))
    assert not e.entry_signal(80, e.Indicators(0, 5, 95, 100, 100))
    assert not e.entry_signal(90, e.Indicators(0, 0, 95, 100, 100))


def test_indicator_formulas_and_warmup() -> None:
    """200봉 워밍업과 단순 ATR14·SMA5·SMA200 원식을 검증한다."""
    start = date(2020, 1, 1)
    candles = [bar(start+i*c.DAY, 100) for i in range(197)]
    candles += [bar(start+i*c.DAY, v) for i, v in zip(range(197, 200), [98, 94, 90])]
    assert e.calculate_indicators(candles[:199]) == {}
    item = e.calculate_indicators(candles)[candles[-1].day]
    assert item.rsi2 == 0
    assert item.atr14 == pytest.approx((11*2+3+5+5)/14)
    assert item.sma5 == pytest.approx((100+100+98+94+90)/5)
    assert item.sma200 == pytest.approx((197*100+98+94+90)/200)
    assert item.close3 == 100
    assert e.entry_signal(90, item)


def test_real_indicators_end_to_end() -> None:
    """실제 합성 OHLC 지표에서 200봉 패닉 진입과 반등 청산까지 검증한다."""
    start = date(2020, 6, 1)
    closes = [100.0]*197 + [98, 94, 90, 96, 98, 102]
    candles = [bar(start+i*c.DAY, close, 92 if i == 200 else (101 if i == 202 else close)) for i, close in enumerate(closes)]
    window = c.Window("dev", start, start+199*c.DAY, start+202*c.DAY)
    result = e.simulate(window, {c.MARKETS[0]: candles}, e.BASE_COST)
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_day == start+200*c.DAY
    assert trade.entry_open == 92
    assert trade.exit_day == start+202*c.DAY
    assert trade.exit_open == 101
    assert trade.exit_reason == "MEAN_REVERT"
    assert list(result.equity.values())[-1]-1 == pytest.approx(trade.net_pnl)


@pytest.mark.parametrize("close,sma,bars,reason", [(101, 101, 1, "MEAN_REVERT"), (95, 110, 1, "STOP_LOSS"), (99, 110, 5, "TIME_STOP"), (99, 110, 4, None)])
def test_exit_types(close: float, sma: float, bars: int, reason: str | None) -> None:
    """평균회귀·고정 ATR 손절·관측봉 시간 청산을 각각 검증한다."""
    item = e.Indicators(50, 99, sma, 100, 100)
    assert e.exit_reason(close, position(), item, bars) == reason
    assert e.exit_reason(close, position(), item, 0) is None


def scenario(missing: tuple[str, int] | None = None, cost: float = 0.0, all_markets: bool = False) -> e.Simulation:
    """첫 종가 패닉 신호 뒤 반등하는 합성 포트폴리오를 재현한다."""
    start = date(2021, 1, 1)
    window = c.Window("dev", start, start, start+5*c.DAY)
    markets = c.MARKETS if all_markets else c.MARKETS[:1]
    prices = {m: [bar(start+i*c.DAY, 90 if i == 0 else 110, 100+10*i) for i in range(6) if missing != (m, i)] for m in markets}

    def indicators(candles: list[c.Candle]) -> dict[date, e.Indicators]:
        """신호와 반등 조건을 날짜별로 고정하는 지표 대역이다."""
        return {b.day: e.Indicators(0 if b.day == start else 100, 2, 100, 100, 100) for b in candles}

    with patch.object(e, "calculate_indicators", side_effect=indicators):
        return e.simulate(window, prices, cost)


def test_lookahead_no_same_day_exit_and_cost() -> None:
    """다음 시가 진입·진입 다음 봉 신호·그 다음 시가 청산과 비용을 검증한다."""
    result = scenario(cost=e.BASE_COST)
    trade = result.trades[0]
    assert trade.entry_day == date(2021, 1, 2)
    assert trade.entry_open == 110
    assert trade.exit_signal_day == date(2021, 1, 3)
    assert trade.exit_day == date(2021, 1, 4)
    assert trade.exit_open == 130
    assert trade.net_pnl == pytest.approx(0.2*(1-e.BASE_COST)/110*130*(1-e.BASE_COST)-0.2)
    assert scenario(cost=e.STRESS_COST).trades[0].net_pnl < trade.net_pnl


def test_fixed_order_and_max_positions() -> None:
    """동시 신호는 고정 순서 다섯 종목만 진입함을 검증한다."""
    result = scenario(all_markets=True)
    assert [t.market for t in result.trades] == list(c.MARKETS[:5])
    assert result.small_entries_skipped == 1
    assert all(t.allocation == pytest.approx(0.2) for t in result.trades)


def test_sells_release_cash_before_entries() -> None:
    """다섯 보유 종목 매도 후 같은 시가에 여섯째 종목 진입을 허용한다."""
    start = date(2021, 1, 1)
    prices: dict[str, list[c.Candle]] = {}
    indicator_maps: list[dict[date, e.Indicators]] = []
    for j, market in enumerate(c.MARKETS):
        signal_index = 0 if j < 5 else 2
        prices[market] = [bar(start+i*c.DAY, 90 if i == signal_index else 110, 100) for i in range(5)]
        indicator_maps.append({start+i*c.DAY: e.Indicators(0 if i == signal_index else 100, 2, 100, 100, 100) for i in range(5)})
    with patch.object(e, "calculate_indicators", side_effect=indicator_maps):
        result = e.simulate(c.Window("dev", start, start, start+4*c.DAY), prices, 0)
    assert len(result.trades) == 5
    assert all(t.exit_day == start+3*c.DAY for t in result.trades)
    assert c.MARKETS[5] in result.positions
    assert result.positions[c.MARKETS[5]].entry_day == start+3*c.DAY


def test_cash_below_five_percent_skipped() -> None:
    """네 보유분 상승 후 남은 현금이 에쿼티 5% 미만이면 진입을 취소한다."""
    start = date(2021, 1, 1)
    prices: dict[str, list[c.Candle]] = {}
    indicator_maps: list[dict[date, e.Indicators]] = []
    for j, market in enumerate(c.MARKETS):
        prices[market] = [bar(start+i*c.DAY, (90 if i == 0 else 1000) if j < 4 else 90, 100) for i in range(3)]
        indicator_maps.append({start+i*c.DAY: e.Indicators(0 if (j < 4 and i == 0) or (j == 4 and i == 1) else 100, 2, 2000, 100, 100) for i in range(3)})
    with patch.object(e, "calculate_indicators", side_effect=indicator_maps):
        result = e.simulate(c.Window("dev", start, start, start+2*c.DAY), prices, 0)
    assert len(result.positions) == 4
    assert c.MARKETS[4] not in result.positions
    assert result.small_entries_skipped == 1


def test_missing_entry_and_delayed_exit() -> None:
    """누락 진입 취소와 청산의 다음 최초 관측 시가 이월을 검증한다."""
    cancelled = scenario((c.MARKETS[0], 1))
    assert cancelled.cancelled_entries == 1
    assert not cancelled.trades and not cancelled.positions
    delayed = scenario((c.MARKETS[0], 3))
    assert delayed.delayed_exits == 1
    assert delayed.trades[0].exit_day == date(2021, 1, 5)
    assert delayed.trades[0].exit_open == 140


def test_observed_bar_time_stop_and_mtm() -> None:
    """시간 청산은 달력 대신 관측봉을 세고 열린 포지션을 MTM만 반영한다."""
    start = date(2021, 1, 1)
    days = [0, 1, 4, 7, 8, 9, 10, 11]
    prices = {c.MARKETS[0]: [bar(start+i*c.DAY, 90, 100) for i in days]}

    def indicators(candles: list[c.Candle]) -> dict[date, e.Indicators]:
        """첫 봉만 진입 신호를 주고 반등과 손절을 비활성화한다."""
        return {b.day: e.Indicators(0 if b.day == start else 100, 10, 110, 100, 120) for b in candles}

    with patch.object(e, "calculate_indicators", side_effect=indicators):
        short = e.simulate(c.Window("dev", start, start, start+9*c.DAY), prices, e.BASE_COST)
        full = e.simulate(c.Window("dev", start, start, start+11*c.DAY), prices, 0)
    assert not short.trades
    assert short.positions
    assert list(short.equity.values())[-1] == pytest.approx(0.8+0.2*(1-e.BASE_COST)*0.9)
    assert full.trades[0].exit_reason == "TIME_STOP"
    assert full.trades[0].exit_signal_day == start+10*c.DAY


def test_exclusion_and_year_mdd() -> None:
    """완료 거래 기여 상위 제외 PF와 2022년 독립 낙폭을 검증한다."""
    day = date(2022, 1, 1)
    trades = [e.Trade(m, day, 100, day, day, 110, "MEAN_REVERT", 0.2, pnl) for m, pnl in zip(c.MARKETS, [0.5, 0.2, -0.1, 0.1, 0.1, 0.1])]
    result = e.Simulation({date(2021, 12, 31): 2, day: 1.5, date(2022, 12, 31): 1.9}, trades, {}, 0, 0, 0)
    top, remaining = e.without_top_market(trades)
    assert top == c.MARKETS[0]
    assert e.net_pf(remaining) == pytest.approx(5)
    assert e.yearly_summary(result)["2022"]["mdd"] == pytest.approx(0.25)
    gates = e.performance_gates(c.DEV, result, result)
    assert gates["checks"]["without_top_market"]
    assert not gates["checks"]["mdd_2022"]
    assert gates["minimum_completed_trades"] == 60


def test_holdout_lock_and_dev_cache(tmp_path: Path) -> None:
    """홀드아웃 잠금과 개발 수집·저장 날짜 경계를 검증한다."""
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert c.resolve_window("holdout", True) == c.HOLDOUT
    calls: list[str] = []

    def fetch(market: str, cursor: str) -> object:
        """범위 외 날짜가 섞인 가짜 API 응답을 반환한다."""
        calls.append(cursor)
        return [dict(day=d, opening_price=100, high_price=100, low_price=100, trade_price=100) for d in ("2025-01-01", "2024-12-31", "2020-06-01")]

    def no_sleep(seconds: float) -> None:
        """합성 수집 시 대기를 생략한다."""

    candles = c.fetch_market(c.MARKETS[0], c.DEV, fetch, no_sleep)
    assert calls == ["2025-01-01T00:00:00Z"]
    assert all(b.day <= c.DEV.end for b in candles)
    path = tmp_path / "cache.gz"
    c.write_cache(path, candles)
    assert c.read_cache(path, c.DEV) == candles
    assert e.evaluate(c.DEV, {})["decision"] == "DATA_INELIGIBLE"
