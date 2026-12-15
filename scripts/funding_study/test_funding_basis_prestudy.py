"""합성 데이터로 펀딩·베이시스 평가와 수집기 캐시 계약을 검증한다."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import collect_funding_basis as collector
import evaluate_funding_basis_prestudy as study

START = study.DEV_START
HOUR = study.HOUR
DAY = study.DAY


def observation(value: str | int, published: datetime | None = None) -> study.Observation:
    """테스트용 수치와 공개 시각을 입력 레코드로 만든다."""
    return study.Observation(Decimal(value), published)


def synthetic(
    start: datetime = START,
    gaps: tuple[int, ...] = (),
    moves: tuple[int, ...] = (0,),
    rounds: tuple[int, ...] = (0,),
) -> study.MarketData:
    """선택한 H1 마감마다 할인 축소와 정산 이벤트를 생성한다."""
    mark = {start + hour * HOUR: observation(990) for hour in range(-2, 50)}
    index = {stamp: observation(1000) for stamp in mark}
    for hour in moves:
        mark[start + hour * HOUR] = observation("990.5")
    spot = {
        start + hour * HOUR: observation(100 if hour < 26 else 110)
        for hour in range(50) if hour not in gaps
    }
    funding = {start + hour * HOUR: observation("-0.0001") for hour in rounds}
    return study.MarketData(funding, mark, index, spot)


@pytest.fixture(autouse=True)
def deny_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """수집기 HTTP 함수가 실제 네트워크에 도달하면 테스트를 실패시킨다."""
    def blocked(*args: object, **kwargs: object) -> Any:
        """실제 연결을 허용하지 않는다."""
        pytest.fail("테스트에서 외부 네트워크를 호출했습니다.")

    monkeypatch.setattr(collector, "urlopen", blocked)


def test_entry_exit_and_transaction_costs() -> None:
    """경계값 신호는 다음 종가에 체결되고 매수·매도 수수료가 각각 차감된다."""
    data = synthetic()
    normal = study.simulate(data, START, START + 2 * DAY)
    stress = study.simulate(data, START, START + 2 * DAY, roundtrip_bps=45)
    trade, = normal.trades
    stress_trade, = stress.trades
    assert trade.entry == START + 2 * HOUR
    assert trade.exit == trade.entry + DAY
    assert trade.net_pnl == pytest.approx(1.1 * (1 - 0.0015) / (1 + 0.0015) - 1)
    assert stress_trade.net_pnl == pytest.approx(1.1 * (1 - 0.00225) / (1 + 0.00225) - 1)
    assert stress_trade.net_pnl < trade.net_pnl
    assert normal.equity[trade.entry] == pytest.approx(1 / 1.0015)


def test_delay_moves_entry_by_one_hour() -> None:
    """공개 지연을 두 시간으로 바꾸면 진입 및 청산이 한 시간 늦어진다."""
    data = synthetic()
    one, = study.simulate(data, START, START + 2 * DAY).trades
    two, = study.simulate(data, START, START + 2 * DAY, delay_hours=2).trades
    assert two.entry == one.entry + HOUR
    assert two.exit == one.exit + HOUR


@pytest.mark.parametrize("source", ["funding", "mark", "index"])
def test_future_publication_raises(source: str) -> None:
    """선택된 펀딩 또는 베이시스가 결정 시각 뒤에 공개됐다면 즉시 실패한다."""
    data = synthetic()
    selected = dict(getattr(data, source))
    selected[START] = study.Observation(selected[START].value, START + 2 * HOUR)
    inputs = {"funding": data.funding, "mark": data.mark, "index": data.index, "spot": data.spot}
    inputs[source] = selected
    with pytest.raises(study.LookAheadError, match="미공개 입력"):
        study.simulate(study.MarketData(**inputs), START, START + 2 * DAY)


def test_missing_settlement_does_not_extend_previous_rate() -> None:
    """직전 회차의 음수 펀딩값으로 08시 정산 결측을 메우지 않는다."""
    data = synthetic(moves=(8,))
    result = study.simulate(data, START, START + 2 * DAY)
    assert not result.trades
    assert result.reasons["funding_missing"] > 0
    assert result.coverage["funding"]["missing"] == 5


def test_off_schedule_funding_disqualifies_round() -> None:
    """중간의 비표준 정산 이후에 이전 8시간 값으로 신호를 내지 않는다."""
    data = synthetic(moves=(4,), rounds=(0, 4))
    result = study.simulate(data, START, START + 8 * HOUR)
    assert not result.trades
    assert result.reasons["funding_off_schedule"] == 4


def test_intervening_settlement_before_slot_disqualifies_eight_hour_rate() -> None:
    """정각 확정값이라도 직전 8시간 내 중간 정산이 있었으면 제외한다."""
    data = synthetic(rounds=(-4, 0))
    result = study.simulate(data, START, START + 8 * HOUR)
    assert not result.trades
    assert result.reasons["funding_off_schedule"] == 8


def test_one_first_signal_and_no_overlap() -> None:
    """회차 내 첫 신호만 소비하고 보유 중에는 새 진입을 예약하지 않는다."""
    data = synthetic(moves=(0, 2, 8, 10, 24, 27), rounds=(0, 8, 24))
    result = study.simulate(data, START, START + 2 * DAY)
    assert len(result.trades) == 1
    assert result.reasons["repeated_signal"] == 3
    assert result.reasons["signal_while_holding"] == 2
    assert result.reasons["position_open_at_period_end"] == 0


def test_missing_entry_does_not_fall_forward() -> None:
    """다음 진입 종가가 결측이면 이후 봉이나 같은 회차에서 재시도하지 않는다."""
    data = synthetic(gaps=(2,), moves=(0, 2))
    result = study.simulate(data, START, START + 2 * DAY)
    assert not result.trades
    assert result.reasons["entry_close_missing"] == 1
    assert result.reasons["repeated_signal"] == 1


def test_missing_exit_uses_next_available_close() -> None:
    """예정 청산 봉이 없으면 다음 종가로 청산하고 지연을 집계한다."""
    data = synthetic(gaps=(26, 27))
    result = study.simulate(data, START, START + 2 * DAY)
    trade, = result.trades
    assert trade.exit == START + 28 * HOUR
    assert trade.exit_delay_hours == 2
    assert result.reasons["exit_delayed"] == 1
    assert result.reasons["exit_delay_hours"] == 2
    assert result.equity[START + 26 * HOUR] == result.equity[START + 25 * HOUR]


def test_open_position_marks_at_period_end_without_using_later_exit() -> None:
    """구간 마지막의 미청산 포지션은 평가액에만 반영한다."""
    result = study.simulate(synthetic(), START, START + DAY)
    assert not result.trades
    assert result.reasons["position_open_at_period_end"] == 1
    assert result.equity[START + DAY] == pytest.approx(1 / 1.0015)


def write_cache(path: Path, data: study.MarketData) -> None:
    """거래소 캐시와 같은 시각 규약으로 합성 gzip 파일을 기록한다."""
    content: dict[str, Any] = {"market": "KRW-BTC", "status": "OK"}
    for name, points in (("candles", data.spot), ("mark", data.mark), ("index", data.index), ("funding", data.funding)):
        offset = timedelta(0) if name == "funding" else HOUR
        key = "rate" if name == "funding" else "c"
        content[name] = [
            {"t": collector.format_utc(stamp - offset), key: str(obs.value)} for stamp, obs in points.items()
        ]
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(content, stream)


def test_holdout_cli_requires_explicit_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """동일 캐시의 홀드아웃 거래는 플래그 없이 집계하거나 출력하지 않는다."""
    path = tmp_path / "KRW-BTC.json.gz"
    write_cache(path, synthetic(start=study.HOLDOUT_START))
    args = ["--cache-dir", str(tmp_path), "--symbols", "BTC"]
    assert study.main(args) == 0
    closed = json.loads(capsys.readouterr().out)
    assert "holdout" not in closed
    assert closed["development"]["roundtrip_trades"] == 0
    assert len(closed["development"]["quarter_net_returns"]) == 4
    assert study.main([*args, "--allow-holdout"]) == 0
    opened = json.loads(capsys.readouterr().out)
    assert opened["development"] == closed["development"]
    assert opened["holdout"]["roundtrip_trades"] == 1
    assert opened["holdout"]["net_profit_factor"] == "Infinity"


def test_portfolio_csv_calmar_correlation_and_weekly_bound(tmp_path: Path) -> None:
    """80/20 결합과 현금 대조군의 위험, 상관, 짝지은 신뢰하한이 재현된다."""
    end = START + 16 * DAY
    alpha: dict[datetime, float] = {}
    rows = ["timestamp,equity"]
    value = 1.0
    for day in range(17):
        stamp = START + day * DAY
        if day:
            value *= 1.01 if (day - 1) % 4 < 2 else 1.02
        alpha[stamp] = value
        baseline_value = (1.02**day) * (0.93 if day % 2 else 1)
        rows.append(f"{stamp.date()},{baseline_value}")
    path = tmp_path / "baseline.csv"
    path.write_text("\n".join(rows), encoding="utf-8")
    baseline = study.read_baseline(path, START, end)
    report = study.portfolio_comparison(alpha, baseline, START, end)
    base_returns = study.daily_returns(list(baseline.values()))
    assert report["risk_resolution"] == "D1"
    assert report["daily_return_correlation"] == pytest.approx(0, abs=1e-10)
    assert report["baseline_80_alpha_20"]["calmar"] > report["baseline_80_cash_20"]["calmar"]
    assert report["mdd_improvement_vs_cash"] > 0
    assert report["incremental_net_return_vs_cash"] == pytest.approx(0.2 * (alpha[end] - 1))
    assert report["weekly_block_one_sided_90pct_lower_bound"] > 0
    flat_returns = {stamp: 1.015**day for day, stamp in enumerate(alpha)}
    assert study.portfolio_comparison(flat_returns, baseline, START, end)["daily_return_correlation"] is None
    assert study.weekly_lower_bound(base_returns, base_returns) == 0
    assert study.weekly_lower_bound([0.01] * 14, [0.0] * 14) == pytest.approx(1.01**14 - 1)


def test_collector_uses_correct_endpoints_and_cache_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP 모의 응답만으로 페이지 경계, 압축 캐시와 매니페스트를 검증한다."""
    calls: list[tuple[str, dict[str, str | int]]] = []
    monkeypatch.setattr(collector, "FETCH_START", START)
    monkeypatch.setattr(collector, "FETCH_END", START + 2 * HOUR)
    monkeypatch.setattr(collector, "CACHE_DIR", tmp_path)

    def fake_rows(url: str, params: dict[str, str | int]) -> list[Any]:
        """요청 경로와 파라미터에 대응하는 거래소 합성 응답을 반환한다."""
        calls.append((url, params))
        stamp_ms = int(START.timestamp() * 1000)
        if url.endswith("/fundingRate"):
            return [{"fundingTime": stamp_ms, "fundingRate": "-0.0001"}]
        if url.endswith("PriceKlines"):
            return [[stamp_ms, "100", "101", "98", "99"]]
        return [{
            "candle_date_time_utc": "2024-12-01T00:00:00", "opening_price": 100,
            "high_price": 101, "low_price": 98, "trade_price": 99, "candle_acc_trade_volume": 42,
        }]

    monkeypatch.setattr(collector, "request_rows", fake_rows)
    assert collector.main(["--symbols", "BTC"]) == 0
    assert [call[0].rsplit("/", 1)[1] for call in calls] == ["fundingRate", "markPriceKlines", "indexPriceKlines", "60"]
    assert calls[0][1]["symbol"] == calls[2][1]["pair"] == "BTCUSDT"
    assert calls[1][1]["endTime"] == int((START + 2 * HOUR).timestamp() * 1000) - 1
    path = tmp_path / "KRW-BTC.json.gz"
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        assert set(json.load(stream)["candles"][0]) == {"t", "o", "h", "l", "c", "v"}
    assert study.load_market(tmp_path, "BTC", START + 2 * HOUR).spot[START + HOUR].value == 99
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert (tmp_path / "SHA256SUMS").read_text(encoding="utf-8") == f"{digest}  KRW-BTC.json.gz\n"
    assert collector.main(["--symbols", "BTC"]) == 0
    assert len(calls) == 4
    assert collector.main(["--symbols", "BTC", "--force"]) == 0
    assert len(calls) == 8
