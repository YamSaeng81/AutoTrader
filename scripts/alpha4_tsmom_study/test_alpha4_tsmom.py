"""외부 통신 없이 동결 규칙을 합성 일봉으로 검증한다."""
from __future__ import annotations

import math
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

import collect_alpha4_candles as c
import evaluate_alpha4_tsmom as e


@pytest.fixture(autouse=True)
def forbid_network() -> Iterator[None]:
    """全 테스트에서 실제 공개 API 호출을 실패시킨다."""
    with patch.object(c, "urlopen", side_effect=AssertionError("외부 네트워크 금지")):
        yield


def bar(day: date, close: float, opening: float | None = None) -> c.Candle:
    """합성 OHLC 봉을 만든다."""
    op = close if opening is None else opening
    return c.Candle(day, op, max(close, op), min(close, op), close)


def scenario(weights: dict[int, dict[str, float]], missing: tuple[str, int] | None = None, cost: float = 0.0) -> e.Simulation:
    """지정된 종가 신호와 개장 가격으로 체결을 재현한다."""
    start = date(2021, 1, 1)
    window = c.Window("dev", start, start, start + 4*c.DAY)
    prices = {m: [bar(start+i*c.DAY, 100+i, 100+10*i) for i in range(5) if missing != (m, i)] for m in c.MARKETS}

    def targets(day: date, indicators: object, bull: object) -> dict[str, float]:
        """테스트에서 지정한 신호만 반환한다."""
        return dict.fromkeys(c.MARKETS, 0.0) | weights.get((day-start).days, {})

    with patch.object(e, "target_weights", side_effect=targets):
        return e.simulate(window, prices, cost)


@pytest.mark.parametrize("wins", [0, 1, 2, 3])
def test_multiscale(wins: int) -> None:
    """세 시계열 비교의 합의 점수와 121봉 워밍업을 검증한다."""
    values = [110.0]*121
    values[-1] = 100
    for lag in (20, 60, 120)[:wins]:
        values[120-lag] = 90
    candles = [bar(date(2020, 1, 1)+i*c.DAY, v) for i, v in enumerate(values)]
    assert not e.calculate_indicators(candles[:120])
    item = e.calculate_indicators(candles)[candles[-1].day]
    assert item.score == wins/3
    assert item.vol20 > 0


def test_regime_and_caps() -> None:
    """약세 알트 대피, BTC 반승수 예외와 총 비중 상한을 검증한다."""
    day = date(2021, 1, 1)
    indicators = {m: {day: e.Indicator(1, 0.0)} for m in c.MARKETS}
    assert sum(e.target_weights(day, indicators, {} ).values()) == 0
    bear = e.target_weights(day, indicators, {day: False})
    assert bear[c.MARKETS[0]] == pytest.approx(0.5*(0.15/math.sqrt(365))*0.5/0.01)
    assert all(bear[m] == 0 for m in c.MARKETS[1:])
    indicators[c.MARKETS[0]][day] = e.Indicator(2/3, 0.01)
    assert e.target_weights(day, indicators, {day: False})[c.MARKETS[0]] == 0
    indicators[c.MARKETS[0]][day] = e.Indicator(1, 0.01)
    assert list(e.target_weights(day, indicators, {day: True}).values()) == pytest.approx([0.25]*4)


def test_lookahead_and_costs() -> None:
    """신호 다음 시가 체결 및 두 비용 시나리오 차감을 검증한다."""
    weights = {0: {c.MARKETS[0]: 0.35}}
    base = scenario(weights, cost=e.BASE_COST)
    stress = scenario(weights, cost=e.STRESS_COST)
    first = base.trades[0]
    assert first["day"] == "2021-01-02"
    assert first["signal_day"] == "2021-01-01"
    assert first["price"] == 110
    assert first["fee"] == pytest.approx(0.35*e.BASE_COST)
    assert list(stress.equity.values())[-1] < list(base.equity.values())[-1]


def test_deadband() -> None:
    """양방향 3%p 미만 스킵과 영 비중 무조건 청산을 검증한다."""
    assert not e.needs_rebalance(0.25, 0.23, 1)
    assert not e.needs_rebalance(0.25, 0.27, 1)
    assert e.needs_rebalance(0.25, 0.20, 1)
    assert e.needs_rebalance(0, 0.001, 1)
    assert not e.needs_rebalance(0, 0, 0)


def test_sell_first_and_fixed_buy_order() -> None:
    """이전 보유분 매도 후 BTC부터 고정 순서 매수함을 검증한다."""
    result = scenario({0: {c.MARKETS[3]: 0.8}, 1: dict.fromkeys(c.MARKETS[:3], 0.3)})
    trades = [t for t in result.trades if t["day"] == "2021-01-03"]
    assert [t["side"] for t in trades] == ["sell", "buy", "buy", "buy"]
    assert [t["market"] for t in trades[1:]] == list(c.MARKETS[:3])


def test_missing_buy_cancelled() -> None:
    """다음 봉 누락 시 매수를 이월하지 않고 취소한다."""
    result = scenario({0: {c.MARKETS[0]: 0.35}}, (c.MARKETS[0], 1))
    assert result.cancelled_entries == 1
    assert not result.trades


def test_missing_exit_delayed() -> None:
    """전량 청산은 누락 다음 최초 관측 시가로 이월한다."""
    result = scenario({0: {c.MARKETS[0]: 0.35}}, (c.MARKETS[0], 2))
    assert result.delayed_exits == 1
    assert result.trades[1]["day"] == "2021-01-04"
    assert result.trades[1]["price"] == 130


def test_pnl_identity_with_open_positions() -> None:
    """부분 매도와 미실현 MTM을 포함한 종목 손익 합계 항등식을 검증한다."""
    weights = {i: dict.fromkeys(c.MARKETS, 0.20 if i < 2 else 0.10) for i in range(4)}
    result = scenario(weights, cost=e.BASE_COST)
    assert sum(result.net_pnl.values()) == pytest.approx(list(result.equity.values())[-1]-1)
    assert any(q > 0 for q in result.quantities.values())


def test_pf_year_mdd_and_exclusion() -> None:
    """일별 PF, 2022 독립 낙폭과 최고 기여 제외 게이트를 검증한다."""
    result = e.Simulation(equity={date(2021, 12, 31): 2, date(2022, 1, 1): 1.6, date(2022, 12, 31): 1.9}, net_pnl=dict(zip(c.MARKETS, [1.1, -0.1, -0.05, -0.05])))
    annual = e.yearly_summary(result)
    assert annual["2022"]["mdd"] == pytest.approx(0.20)
    gates = e.performance_gates(c.DEV, result, result)
    assert not gates["checks"]["mdd_2022"]
    assert not gates["checks"]["without_top_market"]
    assert gates["excluded_market"] == "KRW-BTC"
    assert e.equity_metrics([1.1, 0.99])["daily_pf"] == pytest.approx(1)


def test_window_lock_and_filter(tmp_path: Path) -> None:
    """개발 수집·저장 경계를 지키고 홀드아웃 명시 개방을 요구한다."""
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert c.resolve_window("holdout", True) == c.HOLDOUT
    cursors: list[str] = []

    def fetch(market: str, cursor: str) -> object:
        """경계 밖 응답을 포함한 가짜 페이지를 반환한다."""
        cursors.append(cursor)
        return [dict(day=d, opening_price=100, high_price=100, low_price=100, trade_price=100) for d in ("2025-01-01", "2024-12-31", "2020-06-01")]

    def no_sleep(seconds: float) -> None:
        """테스트 재시도 대기를 생략한다."""

    candles = c.fetch_market("KRW-BTC", c.DEV, fetch, no_sleep)
    assert cursors == ["2025-01-01T00:00:00Z"]
    assert all(b.day.year <= 2024 for b in candles)
    path = tmp_path / "dev.gz"
    c.write_cache(path, candles)
    assert c.read_cache(path, c.DEV) == candles


def test_sma200_warmup() -> None:
    """BTC 200번째 닫힌 봉 전에는 주문이 생성되지 않음을 검증한다."""
    start = date(2020, 1, 1)
    prices = {m: [bar(start+i*c.DAY, 100+i) for i in range(202)] for m in c.MARKETS}
    result = e.simulate(c.Window("dev", start, start, start+201*c.DAY), prices, 0)
    assert result.trades[0]["signal_day"] == (start+199*c.DAY).isoformat()
    assert result.trades[0]["day"] == (start+200*c.DAY).isoformat()


def test_turnover_and_eligibility() -> None:
    """일별 에쿼티 정규화 회전율과 선행 데이터 탈락을 검증한다."""
    result = e.Simulation(equity={date(2021, 1, 1)+i*c.DAY: 1 for i in range(365)}, normalized_notional=8)
    assert e.turnover(result) == 4
    assert e.evaluate(c.DEV, {})["decision"] == "DATA_INELIGIBLE"


def test_retry_and_sample_volatility() -> None:
    """일시 오류 재시도와 ddof=1 변동성 원식을 검증한다."""
    from urllib.error import URLError
    import statistics

    calls: list[str] = []
    waits: list[float] = []

    def fetch(market: str, cursor: str) -> object:
        """첫 요청만 실패시키는 공개 API 대역이다."""
        calls.append(cursor)
        if len(calls) == 1:
            raise URLError("temporary")
        return []

    assert c.request_page("KRW-BTC", "2025-01-01", fetch, waits.append) == []
    assert waits == [0.2, 1.0, 0.2]
    start = date(2020, 1, 1)
    prices = [100.0 + i + (i % 2)*3 for i in range(121)]
    candles = [bar(start+i*c.DAY, v) for i, v in enumerate(prices)]
    expected = statistics.stdev(prices[i]/prices[i-1]-1 for i in range(101, 121))
    assert e.calculate_indicators(candles)[candles[-1].day].vol20 == pytest.approx(expected)
