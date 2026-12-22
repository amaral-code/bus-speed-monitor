"""Buses invented with a known speed must come out with that speed."""

import numpy as np
import pandas as pd
import pytest

from analysis import run, speed

LAT, METRE = -22.9, 1 / (111320 * np.cos(np.radians(22.9)))  # one metre to the east, in degrees
START = pd.Timestamp("2026-12-22 10:00")  # 07:00 in Brasília


def network(km: int = 10) -> dict:
    x = np.arange(0, km + 1) * 1000 * METRE - 43.5
    path = pd.DataFrame({"order": range(len(x)), "lat": LAT, "lon": x})
    stations = pd.DataFrame({"corridor": "C", "piece": "1", "order": range(len(x)), "station": [f"S{i}" for i in range(len(x))], "metre": np.arange(0, km + 1) * 1000.0})
    return {"paths": path.assign(corridor="C", piece="1"), "stations": stations, "lines": path.assign(line="1", direction=0)}


def bus(name: str, metres: np.ndarray, every: int = 60, off: float = 0) -> pd.DataFrame:
    t = START + pd.to_timedelta(np.arange(len(metres)) * every, unit="s")
    return pd.DataFrame({"seen_at": t, "vehicle": name, "line": "1", "direction": 0, "lat": LAT + off / 110600, "lon": metres * METRE - 43.5})


def kmh(t: pd.DataFrame) -> float:
    return t.km.sum() / t.hours.sum()


def test_constant_speed_both_ways():
    out = speed.measure(pd.concat([bus("a", np.arange(0, 10000, 600)), bus("b", np.arange(10000, 0, -400))]), network())
    c = out["corridor"].groupby("way")[["km", "hours"]].sum()
    assert c.km[1] / c.hours[1] == pytest.approx(36, rel=0.01) and c.km[-1] / c.hours[-1] == pytest.approx(24, rel=0.01)
    assert kmh(out["line"]) == pytest.approx(36, rel=0.01)  # the line has one direction only
    assert set(out["corridor"].hour) == {7}


def test_slow_stretch_is_found():
    metres = np.concatenate([np.arange(0, 4000, 600), np.arange(4000, 5000, 100), np.arange(5000, 10000, 600)])
    s = speed.measure(bus("a", metres), network())["segment"].set_index("segment")
    v = s.km / s.hours
    assert v.idxmin() == 4 and v[4] < 10 and v[2] == pytest.approx(36, rel=0.02)


def test_time_stopped_in_traffic_counts_but_parking_does_not():
    moving = np.arange(0, 10000, 600.0)
    stop = np.insert(moving, 8, [moving[7]] * 2)  # two minutes stopped
    parked = np.insert(moving, 8, [moving[7]] * 60)  # one hour parked beside the road
    free, slow, away = (speed.measure(bus("a", m), network())["corridor"] for m in (moving, stop, parked))
    assert slow.hours.sum() == pytest.approx(free.hours.sum() + 2 / 60, abs=1e-3)
    assert away.hours.sum() < free.hours.sum() + 10 / 60


def test_jump_and_other_road_are_left_out():
    jump = np.arange(0, 10000, 600.0)
    jump[6] = 9500
    assert kmh(speed.measure(bus("a", jump), network())["corridor"]) < 60
    with pytest.raises(ValueError, match="No objects|empty"):
        out = speed.measure(bus("a", np.arange(0, 10000, 600.0), off=500), network())["corridor"]
        if out.empty:
            raise ValueError("empty")


def test_distance_is_shared_and_not_lost():
    s = pd.DataFrame({"row": [0], "a": [500.0], "b": [2500.0], "seconds": [120], "way": [1]})
    x = speed.share(s, pd.DataFrame({"start": [0, 1000, 2000], "end": [1000, 2000, 3000]}))
    assert x.metres.tolist() == [500, 1000, 500] and x.seconds.tolist() == [30, 60, 30]


def test_segments_cover_the_line_without_gaps():
    st = pd.DataFrame({"metre": [0, 400, 900, 1500, 1800, 4000, 4300.0], "station": list("abcdefg")})
    c = speed.cuts(st, 4300)
    assert c.start.iloc[0] == 0 and c.end.iloc[-1] == 4300 and (c.start.iloc[1:].to_numpy() == c.end.iloc[:-1].to_numpy()).all() and (c.end - c.start).min() >= 1000


def test_second_collection_of_an_hour_does_not_count_twice():
    a = pd.DataFrame({"hour": [7, 8], "hours": [5.0, 1.0]})
    b = pd.DataFrame({"hour": [8, 9], "hours": [4.0, 2.0]})
    assert speed.best_of(a, b).set_index("hour").hours.to_dict() == {7: 5, 8: 4, 9: 2}


def test_peak_effect_is_recovered():
    rng = np.random.default_rng(0)
    rows = [{"day": "d", "hour": h, "corridor": "C", "way": 1, "group": g, "hours": 2.0, "km": 2 * v * rng.normal(1, 0.03)} for g in range(20) for h, v in ((17, 24), (11, 30))]
    r = run.slower(pd.DataFrame(rows), "Afternoon peak (16h to 19h)", "Midday (10h to 15h)").iloc[0]
    assert r.percent == pytest.approx(-20, abs=1.5) and r.low < r.percent < r.high < 0


def test_another_mix_of_lines_does_not_look_like_speed():
    rows = [("express", 17, 40, 9), ("express", 11, 40, 1), ("local", 17, 18, 5), ("local", 11, 20, 5)]  # line, hour, km/h, hours
    d = pd.DataFrame([{"line": n, "direction": 0, "hour": h, "km": v * t, "hours": float(t)} for n, h, v, t in rows])
    r = run.same_lines(d, "Afternoon peak (16h to 19h)", "Midday (10h to 15h)")
    assert r["percent"] == pytest.approx(100 * ((9 + 4.5) / 14 - 1)) and r["share_of_hours"] == 1


def test_buses_held_use_the_time_really_collected():
    d = pd.DataFrame({"day": "d", "hour": 7, "corridor": "C", "piece": "1", "segment": [0, 1], "way": 1, "km": [10.0, 90.0], "hours": [1.0, 1.0]})
    names = pd.DataFrame({"corridor": "C", "piece": "1", "segment": [0, 1], "start": 0, "end": 1000, "from_station": "a", "to_station": "b"})
    s = run.segments(d, names, "Morning peak (6h to 9h)", pd.DataFrame({"day": ["d"], "hour": [7], "hours": [0.5]}))
    assert s.buses.tolist() == [2, 2] and s.buses_freed.iloc[0] == pytest.approx(2 - 0.4)
