"""The collector must survive days: failures, repeated positions and wrong places."""

import asyncio
from datetime import datetime, timedelta

import pandas as pd
import pytest

from collect import run
from collect.sources import RioBRT, SaoPaulo, SourceError

NOW = datetime(2026, 12, 22, 11, 0)
ROW = {"seen_at": NOW, "vehicle": "A", "line": "10", "direction": 0, "lat": -22.9, "lon": -43.4, "speed": 30.0, "odometer": 1.0}


def test_same_position_is_stored_once(tmp_path):
    s = run.Store(tmp_path, RioBRT.box)
    assert [s.add([ROW], NOW), s.add([ROW], NOW), s.add([ROW | {"seen_at": NOW + timedelta(seconds=60)}], NOW)] == [1, 0, 1]


@pytest.mark.parametrize("change", [{"lat": 0.0, "lon": 0.0}, {"seen_at": NOW - timedelta(days=30)}, {"seen_at": NOW + timedelta(hours=1)}])
def test_old_or_impossible_positions_are_refused(tmp_path, change):
    assert run.Store(tmp_path, RioBRT.box).add([ROW | change], NOW) == 0


def test_waits_longer_after_each_failure():
    assert [run.wait_after(n) for n in range(7)] == [60, 60, 120, 240, 480, 600, 600]


def test_failure_does_not_stop_the_collector(tmp_path, monkeypatch):
    calls, waits = [], []

    async def fetch(self, http):
        calls.append(1)
        if len(calls) in (2, 3):
            raise TimeoutError("no answer")
        now = datetime.now(run.UTC).replace(tzinfo=None, microsecond=0)
        return [ROW | {"vehicle": str(len(calls)), "seen_at": now}]

    async def sleep(seconds):
        waits.append(round(seconds, -1))
        clock[0] += 60

    clock = [0.0]
    monkeypatch.setattr(RioBRT, "fetch", fetch)
    monkeypatch.setattr(run.time, "monotonic", lambda: clock[0])
    assert asyncio.run(run.collect("rio", 5 / 60, tmp_path, sleep)) == 3
    log = pd.read_csv(tmp_path / "rio" / "requests.csv")
    assert waits == [60, 60, 120, 60, 60] and log.status.str.startswith("TimeoutError").sum() == 2
    assert sum(len(pd.read_parquet(f)) for f in tmp_path.glob("rio/*/*.parquet")) == 3


def test_both_cities_give_the_same_columns():
    rio = RioBRT().parse({"veiculos": [{"codigo": "901", "linha": "10", "sentido": "volta", "latitude": -22.9, "longitude": -43.4, "dataHora": 1797936000000, "velocidade": 40.0, "hodometro": 5.0}]})
    sp = SaoPaulo().parse(
        {"hr": "08:00", "l": [{"c": "5105-10", "cl": 1, "sl": 2, "lt0": "", "lt1": "", "qv": 1, "vs": [{"p": 11000, "a": True, "ta": "2026-12-22T11:00:00Z", "py": -23.6, "px": -46.6}]}]}
    )
    assert list(rio[0]) == list(sp[0]) == run.COLUMNS
    assert rio[0]["direction"] == sp[0]["direction"] == 1 and sp[0]["seen_at"] == NOW


def test_changed_layout_is_noticed():
    with pytest.raises(SourceError, match="hodometro"):
        RioBRT().parse({"veiculos": [{"codigo": "901", "linha": "10", "sentido": "ida", "latitude": 0, "longitude": 0, "dataHora": 0, "velocidade": 0}]})
