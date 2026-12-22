"""The study: how slow is the peak, where, and how many buses that costs. Writes results/numbers.json and tables."""

import json

import numpy as np
import pandas as pd

from analysis.speed import GROUPS, ROOT, axis, cuts, network

RESULTS = ROOT / "results"
CITY = "rio"
DAYS = ["2026-12-22"]  # days of the study; the dashboard goes on with every day collected after them
UNTIL = 19  # the study ends at 19h; later collections of the same day do not change it
PERIODS = {"Morning peak (6h to 9h)": [6, 7, 8], "Midday (10h to 15h)": [10, 11, 12, 13, 14], "Afternoon peak (16h to 19h)": [16, 17, 18], "Night (20h to 22h)": [20, 21]}
WORST, ENOUGH = 5, 0.5  # segments in the recommendation; bus-hours a cell needs to be shown


def load(name: str, days: list[str] | None = None) -> pd.DataFrame:
    folders = [f for f in sorted((ROOT / "data" / "speed" / CITY).iterdir()) if days is None or f.name in days]
    d = pd.concat([pd.read_parquet(f / f"{name}.parquet") for f in folders], ignore_index=True)
    return d if days is None else d[d.hour < UNTIL].reset_index(drop=True)


def period(hour: pd.Series) -> pd.Series:
    return hour.map({h: p for p, hs in PERIODS.items() for h in hs})


def speed(d: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Total distance over total time: the speed a passenger feels, stops at stations included."""
    g = d.groupby(by, as_index=False)[["km", "hours"]].sum()
    g["kmh"] = (g.km / g.hours).where(g.hours >= ENOUGH)
    return g


def slower(corridor: pd.DataFrame, peak: str, rest: str, repeats: int = 2000) -> pd.DataFrame:
    """How much slower the peak is, in percent, by corridor and direction. The interval draws groups of buses again."""
    d = corridor.assign(period=period(corridor.hour))
    rows, rng = [], np.random.default_rng(1)
    for (name, way), g in d[d.period.isin([peak, rest])].groupby(["corridor", "way"]):
        t = g.pivot_table(index="group", columns="period", values=["km", "hours"], aggfunc="sum").reindex(range(GROUPS)).fillna(0)
        if len(t.columns) < 4:
            continue
        a, b = (t[("km", p)].to_numpy() for p in (peak, rest)), (t[("hours", p)].to_numpy() for p in (peak, rest))
        (km_p, km_r), (h_p, h_r) = a, b
        if h_p.sum() < 5 or h_r.sum() < 5:
            continue
        pick = rng.integers(0, GROUPS, (repeats, GROUPS))
        draws = km_p[pick].sum(1) / h_p[pick].sum(1) / (km_r[pick].sum(1) / h_r[pick].sum(1)) - 1
        fast, slow = km_r.sum() / h_r.sum(), km_p.sum() / h_p.sum()
        rows.append({"corridor": name, "way": way, "peak_kmh": slow, "rest_kmh": fast, "percent": 100 * (slow / fast - 1),
                     "low": 100 * np.quantile(draws, 0.025), "high": 100 * np.quantile(draws, 0.975)})
    return pd.DataFrame(rows)


def same_lines(lines: pd.DataFrame, peak: str, rest: str) -> dict:
    """The mix of lines changes in the peak and moves the average by itself. Here each line is compared only with itself."""
    d = lines.assign(period=period(lines.hour))
    t = d.groupby(["line", "direction", "period"])[["km", "hours"]].sum().unstack("period")
    both = t[(t["hours"][peak] >= 1) & (t["hours"][rest] >= 1)]
    expected = (both["km"][peak] * both["hours"][rest] / both["km"][rest]).sum()  # hours of the peak at the speed of midday
    return {"percent": 100 * (expected / both["hours"][peak].sum() - 1), "share_of_hours": both["hours"][peak].sum() / t["hours"][peak].sum()}


def always_worst(tables: dict[str, pd.DataFrame]) -> list[dict]:
    """Stretches among the worst of every period."""
    key = ["corridor", "piece", "segment", "way"]
    first, *others = (t.head(WORST) for t in tables.values())
    for t in others:
        first = first.merge(t[key], on=key)
    return first[["corridor", "from_station", "to_station", "way"]].to_dict("records")


def segments(d: pd.DataFrame, names: pd.DataFrame, when: str, clock: pd.DataFrame) -> pd.DataFrame:
    """Speed of each segment in a period, and the buses it holds: bus-hours in one hour of clock."""
    d = d[period(d.hour) == when]
    covered = clock[period(clock.hour) == when].hours.sum()
    g = speed(d, ["corridor", "piece", "segment", "way"]).merge(names, on=["corridor", "piece", "segment"])
    typical = g.groupby("corridor")[["km", "hours"]].sum()
    g["typical"] = g.corridor.map(typical.km / typical.hours)
    g["buses"] = g.hours / covered
    g["buses_freed"] = (g.buses - g.km / g.typical / covered).clip(lower=0)
    return g[g.kmh.notna()].sort_values("buses_freed", ascending=False, ignore_index=True)


def timetable_at(net: dict, service: str = "U") -> pd.DataFrame:
    """Planned speed of each line in the middle of each hour."""
    t = net["timetable"][net["timetable"].service == service]
    rows = []
    for h in range(4, 24):
        now = t[(t.from_second <= h * 3600 + 1800) & (t.to_second > h * 3600 + 1800)]
        rows.append(now.groupby(["line", "direction"], as_index=False).agg(plan=("kmh", "mean"), headway=("headway", "mean")).assign(hour=h))
    return pd.concat(rows)


def against_plan(lines: pd.DataFrame, plan: pd.DataFrame, when: str) -> pd.DataFrame:
    """Measured time against planned time for the same kilometres."""
    d = lines.merge(plan, on=["line", "direction", "hour"])
    d = d[period(d.hour) == when]
    d["planned_hours"] = d.km / d.plan
    g = d.groupby("line", as_index=False)[["km", "hours", "planned_hours"]].sum()
    g = g[g.hours >= 2]
    return g.assign(kmh=g.km / g.hours, plan=g.km / g.planned_hours, percent=100 * (g.planned_hours / g.hours - 1)).sort_values("percent")


def segment_names(net: dict) -> pd.DataFrame:
    out = []
    for (corridor, piece), path in net["paths"].groupby(["corridor", "piece"], sort=False):
        c = cuts(net["stations"][(net["stations"].corridor == corridor) & (net["stations"].piece == piece)], axis(path).length)
        out.append(c.assign(corridor=corridor, piece=piece, segment=range(len(c))))
    return pd.concat(out, ignore_index=True)


def rounded(x):
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    if isinstance(x, list):
        return [rounded(v) for v in x]
    return round(float(x), 2) if isinstance(x, (float, np.floating)) else int(x) if isinstance(x, (int, np.integer)) else x


def summary(days: list[str] | None = None) -> dict:
    """Everything the README and the dashboard say, for some days or for all of them."""
    net = network(CITY)
    names, plan = segment_names(net), timetable_at(net)
    corridor, segment, line, clock = (load(n, days) for n in ("corridor", "segment", "line", "clock"))
    measured = corridor.assign(period=period(corridor.hour)).groupby("period").hours.sum()
    seen = [p for p in PERIODS if measured.get(p, 0) >= 10]
    rest = "Midday (10h to 15h)"
    peaks = [p for p in seen if "peak" in p] if rest in seen else []
    return {
        "days": sorted(corridor.day.unique()), "hours": sorted(int(h) for h in corridor.hour.unique()), "km": corridor.km.sum(), "bus_hours": corridor.hours.sum(), "periods": seen,
        "by_hour": speed(corridor, ["corridor", "hour"]), "all_by_period": speed(corridor.assign(period=period(corridor.hour)), ["period"]),
        "by_period": speed(corridor.assign(period=period(corridor.hour)), ["corridor", "period"]),
        "slower": {p: slower(corridor, p, rest) for p in peaks}, "same_lines": {p: same_lines(line, p, rest) for p in peaks},
        "segments": {p: segments(segment, names, p, clock) for p in seen}, "segment_hour": speed(segment, ["corridor", "piece", "segment", "hour"]).merge(names, on=["corridor", "piece", "segment"]),
        "plan": {p: against_plan(line, plan, p) for p in seen}, "names": names,
    }


def numbers(s: dict) -> dict:
    total = s["all_by_period"].set_index("period").kmh
    out = {"days": s["days"], "hours": s["hours"], "km": s["km"], "bus_hours": s["bus_hours"], "kmh": {p: total[p] for p in s["periods"]},
           "corridors": {p: g.set_index("corridor").kmh.to_dict() for p, g in s["by_period"].groupby("period") if p in s["periods"]}, "peak": {}}
    for p, t in s["slower"].items():
        first = t.sort_values("percent").iloc[0]
        out["peak"][p] = {"most_slowed": first.to_dict(), "proven": int((t.high < 0).sum()), "compared": len(t), "same_lines": s["same_lines"][p]}
    for p in s["periods"]:
        top, plan = s["segments"][p].head(WORST), s["plan"][p]
        out.setdefault("worst", {})[p] = {"buses": top.buses.sum(), "freed": top.buses_freed.sum(), "km": ((top.end - top.start) / 1000).sum(), "all_buses": s["segments"][p].buses.sum(),
                                          "first": {k: top.iloc[0][k] for k in ("corridor", "from_station", "to_station", "way", "kmh", "typical")}}
        out.setdefault("plan", {})[p] = {"lines": len(plan), "late": int((plan.percent < -10).sum()), "percent": 100 * (plan.planned_hours.sum() / plan.hours.sum() - 1),
                                         "worst": plan.iloc[0][["line", "kmh", "plan", "percent"]].to_dict()}
    out["always_worst"] = always_worst(s["segments"])
    late = [set(t[t.percent < -10].line) for t in s["plan"].values()]
    out["always_late"] = sorted(set.intersection(*late))
    return rounded(out)


def main() -> None:
    s = summary(DAYS)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "numbers.json").write_text(json.dumps(numbers(s), indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    s["by_hour"].to_csv(RESULTS / "corridor_by_hour.csv", index=False, float_format="%.2f", lineterminator="\n")
    pd.concat([t.assign(period=p) for p, t in s["segments"].items()]).to_csv(RESULTS / "segments.csv", index=False, float_format="%.2f", lineterminator="\n")
    pd.concat([t.assign(period=p) for p, t in s["plan"].items()]).to_csv(RESULTS / "against_timetable.csv", index=False, float_format="%.2f", lineterminator="\n")
    if s["slower"]:
        pd.concat([t.assign(period=p) for p, t in s["slower"].items()]).to_csv(RESULTS / "peak_effect.csv", index=False, float_format="%.2f", lineterminator="\n")
    print(f"study written: {', '.join(DAYS)}, {s['km']:,.0f} km")


if __name__ == "__main__":
    main()
