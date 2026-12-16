"""외부 통신 없이 H4 추세 확장 규칙을 합성 데이터로 검증한다."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

import collect_alpha6_h4_candles as c
import evaluate_alpha6_h4 as e

START = datetime(2021, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def forbid_network() -> Iterator[None]:
    """실제 API 호출을 모든 테스트에서 금지한다."""
    with patch.object(c, "urlopen", side_effect=AssertionError("외부 네트워크 금지")):
        yield


def bar(stamp: datetime, close: float, opening: float | None = None) -> c.Candle:
    """유효한 합성 H4 봉을 생성한다."""
    op = close if opening is None else opening
    return c.Candle(stamp, op, max(op, close)+1, min(op, close)-1, close)


def row(stamp: datetime) -> dict[str, object]:
    """공개 API 형태의 합성 응답 행을 만든다."""
    return dict(candle_date_time_utc=stamp.isoformat(), opening_price=100, high_price=101, low_price=99, trade_price=100)


@pytest.mark.parametrize("stamp", ["2021-01-01T01:00:00Z", "2021-01-01T04:01:00Z", "2021-01-01T04:00:01Z", "2021-01-01T04:00:00+09:00", "2021-01-01T04:00:00.000001Z"])
def test_invalid_h4_timestamp(stamp: str) -> None:
    """UTC 경계 밖 시각과 비영 시간대 및 마이크로초를 거부한다."""
    with pytest.raises(ValueError):
        c.parse_day({"candle_date_time_utc": stamp})


def test_paging_dedup_cache_and_lock(tmp_path: Path) -> None:
    """역방향 커서·정렬·중복제거·원자 캐시와 홀드아웃 잠금을 검증한다."""
    window = c.Window("dev", START, START, START+3*c.DAY)
    calls: list[str] = []
    waits: list[float] = []

    def fetch(market: str, cursor: str) -> object:
        """중복과 범위 밖 봉이 섞인 두 페이지를 반환한다."""
        calls.append(cursor)
        return ([row(START+4*c.DAY), row(START+3*c.DAY), row(START+2*c.DAY)] if len(calls) == 1 else [row(START+2*c.DAY), row(START), row(START)])

    candles = c.fetch_market(c.MARKETS[0], window, fetch, waits.append)
    assert calls == ["2021-01-01T16:00:00Z", "2021-01-01T08:00:00Z"]
    assert waits == [0.15, 0.15]
    assert [b.day for b in candles] == [START, START+2*c.DAY, START+3*c.DAY]
    path = tmp_path / "cache.gz"
    c.write_cache(path, candles)
    assert c.read_cache(path, window) == candles
    assert list(tmp_path.iterdir()) == [path]
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert c.resolve_window("holdout", True) == c.HOLDOUT
    assert c.normalize([row(c.DEV.end), row(c.DEV.end+c.DAY)], c.DEV)[-1].day == c.DEV.end


def test_retry() -> None:
    """429와 서버 오류는 지수 대기 후 재시도함을 검증한다."""
    waits: list[float] = []
    with patch.object(c, "fetch_page", side_effect=[HTTPError("url", 429, "rate", None, None), HTTPError("url", 503, "busy", None, None), []]) as fetch:
        assert c.request_page("KRW-BTC", "cursor", fetch, waits.append) == []
    assert waits == [0.15, 1, 0.15, 2, 0.15]


def test_ema_seed_and_warmup() -> None:
    """EMA180의 SMA 시드·재귀식과 185번째 봉 자격을 검증한다."""
    closes = [float(i+1) for i in range(185)]
    emas = e.ema180(closes)
    assert all(v is None for v in emas[:179])
    assert emas[179] == 90.5
    assert emas[180] == pytest.approx(90.5+(2/181)*(181-90.5))
    candles = [bar(START+i*c.DAY, value) for i, value in enumerate(closes)]
    assert not e.calculate_indicators(candles[:184])
    item = e.calculate_indicators(candles)[candles[-1].day]
    assert item.hh48_prev == 184
    assert item.ll24_prev == 161
    assert (item.atr12, item.atr24, item.atr72) == (2, 2, 2)
    assert item.ema180 == emas[-1]


def test_entry_boundaries_and_sizing() -> None:
    """BTC·개별 EMA·돌파·ATR 확장 엄격 경계와 일환산 사이징을 검증한다."""
    item = e.Indicators(90, 99, 80, 1.16, 1, 1)
    assert e.entry_signal(100, item, True)
    assert not e.entry_signal(100, item, False)
    assert not e.entry_signal(99, item, True)
    assert not e.entry_signal(90, item, True)
    assert not e.entry_signal(100, e.Indicators(90, 99, 80, 1.15, 1, 1), True)
    assert not e.entry_signal(100, e.Indicators(90, 99, 80, 2, 1, 0), True)
    assert not e.entry_signal(100, e.Indicators(90, 99, 80, 2, 0, 1), True)
    assert e.target_weight(100, 0.01) == 0.25
    assert e.target_weight(100, 10) == pytest.approx(0.008/(0.1*6**0.5))


@pytest.mark.parametrize("close,highest,ll,atr,reason", [(89, 100, 90, 10, "LL24"), (95, 100, 90, 1, "CHANDELIER"), (89, 100, 90, 1, "LL24+CHANDELIER"), (96.5, 100, 90, 1, None)])
def test_exit_boundaries(close: float, highest: float, ll: float, atr: float, reason: str | None) -> None:
    """LL24와 3.5배 Chandelier 단독·동시·엄격 경계를 검증한다."""
    assert e.exit_reason(close, highest, e.Indicators(90, 100, ll, 2, atr, 1)) == reason


def scenario(missing: tuple[str, int] | None = None, cost: float = 0.0, atr: float = 1.0) -> e.Simulation:
    """첫 신호 진입 뒤 하락하는 네 종목 합성 체결을 재현한다."""
    prices = {m: [bar(START+i*c.DAY, 110 if i == 0 else 90, 100+10*i) for i in range(7) if missing != (m, i)] for m in c.MARKETS}

    def indicators(candles: list[c.Candle]) -> dict[datetime, e.Indicators]:
        """첫 봉만 진입 조건을 충족하도록 지표를 고정한다."""
        return {b.day: e.Indicators(100, 100, 95, 2, atr, 1) for b in candles}

    with patch.object(e, "calculate_indicators", side_effect=indicators):
        return e.simulate(c.Window("dev", START, START, START+6*c.DAY), prices, cost)


def test_next_open_no_entry_bar_exit_fixed_order_costs() -> None:
    """다음 H4 시가·진입 당봉 청산 금지·고정 순서 및 비용을 검증한다."""
    base = scenario(cost=e.BASE_COST)
    stress = scenario(cost=e.STRESS_COST)
    assert [t.market for t in base.trades] == list(c.MARKETS)
    trade = base.trades[0]
    assert trade.entry_day == START+c.DAY and trade.entry_open == 110
    assert trade.exit_signal_day == START+2*c.DAY
    assert trade.exit_day == START+3*c.DAY and trade.exit_open == 130
    assert trade.net_pnl == pytest.approx(0.25*(1-e.BASE_COST)/110*130*(1-e.BASE_COST)-0.25)
    assert stress.trades[0].net_pnl < trade.net_pnl


def test_sell_first_releases_cash() -> None:
    """세 포지션 매도대금으로 기존 현금을 넘는 네 번째 진입을 체결한다."""
    prices: dict[str, list[c.Candle]] = {}
    maps: list[dict[datetime, e.Indicators]] = []
    for j, market in enumerate(c.MARKETS):
        closes = [110, 1000, 900, 900] if j < 3 else [90, 90, 110, 110]
        prices[market] = [bar(START+i*c.DAY, value, 900 if i == 3 and j < 3 else 100) for i, value in enumerate(closes)]
        maps.append({START+i*c.DAY: e.Indicators(100, 100 if ((j < 3 and i == 0) or (j == 3 and i == 2)) else 2000,
            950 if i >= 2 and j < 3 else 80, 2, 1, 1) for i in range(4)})
    with patch.object(e, "calculate_indicators", side_effect=maps):
        result = e.simulate(c.Window("dev", START, START, START+3*c.DAY), prices, 0)
    assert len(result.trades) == 3
    position = result.positions[c.MARKETS[3]]
    assert position.entry_day == START+3*c.DAY
    assert position.allocation > 0.25


def test_real_indicator_end_to_end() -> None:
    """185봉 실제 합성 지표에서 확장 돌파·다음 시가·청산을 연결한다."""
    closes = [100.0]*184 + [130, 130, 90, 80]
    candles = [bar(START+i*c.DAY, value) for i, value in enumerate(closes)]
    window = c.Window("dev", START, START, START+187*c.DAY)
    result = e.simulate(window, dict.fromkeys(c.MARKETS, candles), e.BASE_COST)
    assert len(result.trades) == 4
    assert result.trades[0].entry_day == START+185*c.DAY
    assert result.trades[0].exit_signal_day == START+186*c.DAY
    assert result.trades[0].exit_day == START+187*c.DAY


def test_missing_cancel_delayed_and_small_skip() -> None:
    """결측 진입 취소·청산 지연과 3% 미만 사이징 스킵을 검증한다."""
    cancel = scenario((c.MARKETS[0], 1))
    assert cancel.cancelled_entries == 1
    assert all(t.market != c.MARKETS[0] for t in cancel.trades)
    delayed = scenario((c.MARKETS[0], 3))
    assert delayed.delayed_exits == 1
    assert delayed.trades[-1].exit_day == START+4*c.DAY
    small = scenario(atr=20)
    assert small.small_entries_skipped == 4
    assert not small.trades and not small.positions


def test_daily_equity_coverage_and_gates() -> None:
    """마지막 관측 슬롯 일별 집계·슬롯 커버리지·상위 제외와 2022 낙폭을 검증한다."""
    result = scenario(cost=e.BASE_COST)
    assert list(result.equity) == [date(2021, 1, 1), date(2021, 1, 2)]
    assert list(result.equity.values())[-1]-1 == pytest.approx(sum(t.net_pnl for t in result.trades))
    window = c.Window("dev", START, START, START+5*c.DAY)
    ratios = e.coverage(window, {m: [bar(START+i*c.DAY, 100) for i in (1, 2, 4, 5)] for m in c.MARKETS})
    assert list(ratios.values()) == [0.8]*4
    day = datetime(2022, 1, 1, tzinfo=timezone.utc)
    trades = [e.Trade(m, day, 100, day, day, 110, "LL24", 0.25, pnl) for m, pnl in zip(c.MARKETS, [0.5, 0.2, -0.1, 0.1])]
    sample = e.Simulation({date(2021, 12, 31): 2, date(2022, 1, 1): 1.6, date(2022, 12, 31): 1.9}, trades, {}, 0, 0, 0)
    gates = e.performance_gates(c.DEV, sample, sample)
    assert e.yearly_summary(sample)["2022"]["mdd"] == pytest.approx(0.2)
    assert not gates["checks"]["mdd_2022"]
    assert gates["checks"]["without_top_market"]
    assert gates["without_top_market"]["excluded_market"] == c.MARKETS[0]
    assert e.evaluate(c.DEV, {})["decision"] == "DATA_INELIGIBLE"
