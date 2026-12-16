"""외부 통신 없이 Alpha #10 이중 시장폭·트레일링 청산 규칙과 회계를 합성 검증한다."""
from __future__ import annotations

import ast
import math
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import pytest
import collect_alpha10_h4_candles as c
import evaluate_alpha10_h4_bt as e

START = datetime(2021, 1, 4, tzinfo=timezone.utc)
HERE = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def no_network() -> Iterator[None]:
    """실제 네트워크 호출을 금지한다."""
    with patch.object(c, "urlopen", side_effect=AssertionError("통신 금지")):
        yield


def bar(day: datetime, close: float = 100.0, opening: float = 100.0) -> c.Candle:
    """유효한 합성 H4 봉을 생성한다."""
    return c.Candle(day, opening, max(close, opening), min(close, opening), close)


def window(days: int = 2) -> c.Window:
    """합성 거래 구간을 START 이후 지정 일수로 만든다."""
    return c.Window("dev", START - 200*c.DAY, START, START + timedelta(days=days) - c.DAY)


def item(ema: float = 90.0, r84: float = 0.1, r168: float = 0.1, atr: float = 1.0) -> e.Indicators:
    """합성 지표 묶음을 생성한다."""
    return e.Indicators(ema, r84, r168, atr)


def series(n: int, close: float = 100.0) -> list[c.Candle]:
    """START부터 n개 봉 시리즈를 만든다."""
    return [bar(START + i*c.DAY, close, close) for i in range(n)]


def test_universe_fixed_order() -> None:
    """유니버스 6종목 고정 순서를 검증한다."""
    assert c.MARKETS == ("KRW-BTC", "KRW-ETH", "KRW-SOL", "KRW-XRP", "KRW-ADA", "KRW-DOGE")


def test_ema_seed_and_recursion() -> None:
    """EMA120 SMA 시드와 2/121 재귀식을 검증한다."""
    values = [float(i+1) for i in range(130)]
    ema = e.ema120(values)
    assert ema[118] is None and ema[119] == 60.5
    assert ema[120] == pytest.approx(60.5 + 2/121*(121-60.5))


def test_qualification_and_indicators() -> None:
    """170봉 자격과 ret84·ret168·ATR24 정의를 검증한다."""
    values = [float(i+1) for i in range(170)]
    bars = [bar(START+i*c.DAY, v, v) for i, v in enumerate(values)]
    assert not e.calculate_indicators(bars[:169])
    got = e.calculate_indicators(bars)[bars[-1].day]
    assert got.ret84 == pytest.approx(170/86-1)
    assert got.ret168 == pytest.approx(170/2-1)
    assert got.atr24 == 1


def test_atr24_window_uses_last_24_tr() -> None:
    """ATR24가 봉 i-23..i의 TR만 평균하는지 검증한다."""
    bars = [bar(START+i*c.DAY, 100, 100) for i in range(170)]
    bars[145] = c.Candle(bars[145].day, 100, 150, 100, 100)  # i-24: 제외
    bars[146] = c.Candle(bars[146].day, 100, 124, 100, 100)  # i-23: 포함
    got = e.calculate_indicators(bars)[bars[-1].day]
    assert got.atr24 == pytest.approx(24/24)


def test_target_weight_formula_and_cap() -> None:
    """변동성 역가중 비중과 하한·15% 상한을 검증한다."""
    assert e.target_weight(100, 4) == pytest.approx(0.006/(0.04*math.sqrt(6)))
    assert e.target_weight(100, 0.01) == 0.15


def test_entry_signal_conditions() -> None:
    """진입 조건 각각이 필수인지 검증한다."""
    assert e.entry_signal(True, 100, item())
    assert not e.entry_signal(False, 100, item())
    assert not e.entry_signal(True, 90, item())
    assert not e.entry_signal(True, 100, item(r84=0))
    assert not e.entry_signal(True, 100, item(r168=-0.1))
    assert not e.entry_signal(True, 100, item(atr=0))


def test_exit_reason_order() -> None:
    """복수 청산 사유가 고정 순서로 + 연결되는지 검증한다."""
    assert e.exit_reason(True, 100, item(), 100) == ""
    assert e.exit_reason(False, 80, item(), 100) == "BREADTH_OFF+EMA120_BREAK+CHANDELIER"
    assert e.exit_reason(True, 96, item(ema=90, atr=1), 100) == "CHANDELIER"
    assert e.exit_reason(True, 97, item(ema=90, atr=1), 100) == ""


def test_dual_breadth_requires_both() -> None:
    """BTC·ETH 모두 관측되고 EMA 위여야 시장폭이 참인지 검증한다."""
    d = START
    bars = {"KRW-BTC": {d: bar(d)}, "KRW-ETH": {d: bar(d)}}
    ind = {"KRW-BTC": {d: item()}, "KRW-ETH": {d: item()}}
    assert e.dual_breadth_bull(d, bars, ind)
    ind["KRW-ETH"] = {d: item(ema=100)}
    assert not e.dual_breadth_bull(d, bars, ind)
    ind["KRW-ETH"] = {d: item()}
    bars["KRW-ETH"] = {}
    assert not e.dual_breadth_bull(d, bars, ind)


def bull_inputs(n: int) -> tuple[dict[str, list[c.Candle]], dict[str, dict[datetime, e.Indicators]]]:
    """BTC·ETH·SOL 상승 레짐 합성 입력을 만든다."""
    prices = {m: series(n) for m in ("KRW-BTC", "KRW-ETH", "KRW-SOL")}
    ind = {m: {b.day: item() for b in prices[m]} for m in prices}
    return prices, ind


def simulate_direct(prices: dict[str, list[c.Candle]], ind: dict[str, dict[datetime, e.Indicators]], days: int, cost: float = 0.0) -> e.Simulation:
    """첫 봉 객체로 종목을 식별해 주입 지표로 시뮬레이션한다."""
    owners = {id(s[0]): m for m, s in prices.items() if s}
    with patch.object(e, "calculate_indicators", side_effect=lambda candles: ind.get(owners.get(id(candles[0]), ""), {}) if candles else {}):
        return e.simulate(window(days), prices, cost)


def test_entry_next_open_and_sizing() -> None:
    """신호 다음 봉 시가 체결과 목표 비중 배분을 검증한다."""
    prices, ind = bull_inputs(12)
    sim = simulate_direct(prices, ind, 2)
    assert set(sim.positions) == {"KRW-BTC", "KRW-ETH", "KRW-SOL"}
    pos = sim.positions["KRW-BTC"]
    assert pos.entry_day == START + c.DAY
    assert pos.allocation == pytest.approx(0.15)


def test_no_exit_on_entry_bar_and_breadth_off() -> None:
    """진입 당봉 청산 금지와 BREADTH_OFF 다음 시가 청산을 검증한다."""
    prices, ind = bull_inputs(12)
    entry = START + c.DAY
    ind["KRW-BTC"][entry] = item(ema=200)  # 진입 체결 당봉: 청산 판정 금지 대상
    assert not simulate_direct(prices, ind, 2).trades
    ind["KRW-BTC"][entry + c.DAY] = item(ema=200)
    sim = simulate_direct(prices, ind, 2)
    assert len(sim.trades) == 3 and all(t.exit_reason.startswith("BREADTH_OFF") for t in sim.trades)
    assert all(t.exit_day == entry + 2*c.DAY for t in sim.trades)


def test_chandelier_uses_highest_close() -> None:
    """최고 종가 기준 샹들리에 청산을 검증한다."""
    prices, ind = bull_inputs(12)
    sol = prices["KRW-SOL"]
    sol[2] = bar(sol[2].day, 110, 100)
    sol[3] = bar(sol[3].day, 106, 110)
    sim = simulate_direct(prices, ind, 2)
    trade = next(t for t in sim.trades if t.market == "KRW-SOL")
    assert trade.exit_reason == "CHANDELIER" and trade.exit_signal_day == sol[3].day


def test_sell_carry_when_bar_missing() -> None:
    """결측 봉에서 매도가 이월되어 delayed_exits가 집계되는지 검증한다."""
    prices, ind = bull_inputs(12)
    sol = prices["KRW-SOL"]
    ind["KRW-SOL"][sol[3].day] = item(ema=200)
    del sol[4]
    sim = simulate_direct(prices, ind, 2)
    trade = next(t for t in sim.trades if t.market == "KRW-SOL")
    assert trade.exit_day == START + 5*c.DAY and sim.delayed_exits == 1


def test_buy_cancel_when_bar_missing() -> None:
    """결측 봉에서 매수가 취소되는지 검증한다."""
    prices, ind = bull_inputs(12)
    del prices["KRW-SOL"][1]
    sim = simulate_direct(prices, ind, 2)
    assert sim.cancelled_entries == 1


def test_cost_accounting() -> None:
    """비용 포함 순손익 회계를 검증한다."""
    prices, ind = bull_inputs(12)
    ind["KRW-BTC"][START + 2*c.DAY] = item(ema=200)
    sim = simulate_direct(prices, ind, 2, cost=0.0015)
    t = next(t for t in sim.trades if t.market == "KRW-SOL")
    assert t.net_pnl == pytest.approx(t.allocation*((1-0.0015)**2-1))


def test_small_order_skip() -> None:
    """에쿼티 3% 미만 배분 스킵을 검증한다."""
    prices, ind = bull_inputs(12)
    for d in ind["KRW-SOL"]:
        ind["KRW-SOL"][d] = item(atr=50)
    sim = simulate_direct(prices, ind, 2)
    assert "KRW-SOL" not in sim.positions and sim.small_orders_skipped >= 1


def trade(market: str, pnl: float) -> e.Trade:
    """합성 완료 거래를 만든다."""
    return e.Trade(market, START, 1, START, START, 1, "X", 0.1, pnl)


def test_net_pf_and_top_market() -> None:
    """PF와 최고 수익 종목 제외를 검증한다."""
    trades = [trade("KRW-BTC", 3), trade("KRW-ETH", -1), trade("KRW-SOL", 2)]
    assert e.net_pf(trades) == 5
    top, rest = e.without_top_market(trades)
    assert top == "KRW-BTC" and len(rest) == 2


def test_drawdown_and_sharpe() -> None:
    """MDD와 샤프 계산을 검증한다."""
    assert e.max_drawdown([1.2, 0.9, 1.0], 1.0) == pytest.approx(0.25)
    assert e.sharpe([1.0, 1.0], 1.0) == 0.0


def test_gate_minimum_trades() -> None:
    """dev 60·holdout 30 최소 거래 기준을 검증한다."""
    sim = e.Simulation({START.date(): 1.0}, [], {}, 0, 0, 0)
    assert e.performance_gates(c.DEV, sim, sim)["minimum_completed_trades"] == 60
    assert e.performance_gates(c.HOLDOUT, sim, sim)["minimum_completed_trades"] == 30
    assert "mdd_2022" in e.performance_gates(c.DEV, sim, sim)["checks"]


def test_holdout_lock() -> None:
    """--allow-holdout 없는 홀드아웃 개방을 거부한다."""
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert c.resolve_window("holdout", True) is c.HOLDOUT


def test_retry_and_reverse_paging() -> None:
    """429 재시도와 역방향 페이징 커서 진행을 검증한다."""
    w = c.Window("dev", START, START, START + 2*c.DAY)
    calls: list[str] = []
    def fetcher(market: str, cursor: str) -> object:
        """첫 요청은 429, 이후는 커서 직전 봉 하나를 돌려준다."""
        calls.append(cursor)
        if len(calls) == 1:
            raise HTTPError("u", 429, "busy", None, BytesIO())  # type: ignore[arg-type]
        stamp = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
        return [{"candle_date_time_utc": (stamp - c.DAY).isoformat(), "opening_price": 1, "high_price": 1, "low_price": 1, "trade_price": 1}]
    sleeps: list[float] = []
    got = c.fetch_market("KRW-BTC", w, fetcher, sleeps.append)
    assert len(got) == 3 and 0.15 in sleeps and 1.0 in sleeps


def test_atomic_cache_roundtrip(tmp_path: Path) -> None:
    """gzip 캐시 원자 기록·읽기를 검증한다."""
    w = window()
    path = c.cache_path(tmp_path, "KRW-BTC", w)
    c.write_cache(path, series(3))
    assert path.name == "KRW-BTC_dev.json.gz" and len(c.read_cache(path, w)) == 3
    assert list(tmp_path.iterdir()) == [path]


def test_data_ineligible() -> None:
    """유효 봉 비율 미달 시 DATA_INELIGIBLE을 반환한다."""
    assert e.evaluate(window(), {})["decision"] == "DATA_INELIGIBLE"


def test_sources_utf8_typed_docstrings() -> None:
    """모든 함수의 타입 힌트·한국어 Docstring·UTF-8을 검증한다."""
    for name in ("collect_alpha10_h4_candles.py", "evaluate_alpha10_h4_bt.py", "test_alpha10_h4_bt.py"):
        text = (HERE/name).read_bytes().decode("utf-8")
        assert "\ufffd" not in text
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(node) or ""
                assert node.returns is not None and any("\uac00" <= ch <= "\ud7a3" for ch in doc), node.name
