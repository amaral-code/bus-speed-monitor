"""From positions to speed: each bus is placed on its corridor, and the distance between two positions is shared among the segments it crossed.

python -m analysis.speed rio       reads data/raw/rio, writes data/speed/rio/<day>/ (small tables, versioned)
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
METRES = "EPSG:31983"  # SIRGAS 2000 / UTM 23S: distances in metres, good for Rio and São Paulo
ZONE = "America/Sao_Paulo"
NEAR = 40  # metres from the axis of the corridor
GAP = (15, 180)  # seconds between two positions of the same bus
FASTEST = 100  # km/h; above it is a jump of the GPS
MOVED, WINDOW = 150, 3  # a bus that moves less than 150 m in about seven minutes is parked, and has no direction
TERMINAL = 300  # metres left out at each end of a piece: buses wait there
SEGMENT = 1000  # shortest segment; stations closer than this are joined
GROUPS = 20  # buses divided in groups, to measure uncertainty


def to_metres(lat: pd.Series, lon: pd.Series) -> np.ndarray:
    return gpd.GeoSeries(gpd.points_from_xy(lon, lat), crs="EPSG:4326").to_crs(METRES).to_numpy()


def axis(path: pd.DataFrame) -> shapely.LineString:
    return shapely.LineString(shapely.get_coordinates(to_metres(path.lat, path.lon)))


def cuts(stations: pd.DataFrame, length: float) -> pd.DataFrame:
    """Segments between stations, at least one kilometre long. `start` and `end` in metres along the axis."""
    metre = stations.metre.to_numpy() * length / max(stations.metre.max(), 1)
    keep = [0]
    for i in range(1, len(metre)):
        if metre[i] - metre[keep[-1]] >= SEGMENT:
            keep.append(i)
    if keep[-1] != len(metre) - 1:  # what is left at the end joins the last segment
        keep[-1 if len(keep) > 1 else len(keep):] = [len(metre) - 1]
    names = stations.station.to_numpy()
    return pd.DataFrame({"start": metre[keep[:-1]], "end": metre[keep[1:]], "from_station": names[keep[:-1]], "to_station": names[keep[1:]]})


def read(folder: Path) -> pd.DataFrame:
    df = pd.concat([pd.read_parquet(f) for f in sorted(folder.glob("*/*.parquet"))], ignore_index=True)
    return df.drop_duplicates(["vehicle", "seen_at"]).sort_values(["vehicle", "seen_at"], ignore_index=True)


def steps(d: pd.DataFrame, line: shapely.LineString, points: np.ndarray) -> pd.DataFrame:
    """Consecutive positions of the same bus on one axis: metres before and after, seconds, and direction (+1 or -1)."""
    metre, off = shapely.line_locate_point(line, points), shapely.distance(line, points)
    vehicle, time = d.vehicle.to_numpy(), d.seen_at.to_numpy("datetime64[s]").astype(np.int64)
    n = len(d)
    i = np.arange(n - 1)
    seconds = time[1:] - time[:-1]
    speed = 3.6 * np.abs(metre[1:] - metre[:-1]) / np.maximum(seconds, 1)
    ok = (vehicle[1:] == vehicle[:-1]) & (off[1:] < NEAR) & (off[:-1] < NEAR) & (seconds >= GAP[0]) & (seconds <= GAP[1]) & (speed < FASTEST)
    # direction: the progress in the neighbourhood, because a stopped bus trembles back and forth
    first, last = np.maximum(i - WINDOW, 0), np.minimum(i + 1 + WINDOW, n - 1)
    for _ in range(WINDOW):  # the window stops where the trip stops: another bus, or away from the axis
        first = np.where((vehicle[first] != vehicle[i]) | (off[first] >= NEAR) | (time[i] - time[first] > 600), np.minimum(first + 1, i), first)
        last = np.where((vehicle[last] != vehicle[i]) | (off[last] >= NEAR) | (time[last] - time[i] > 600), np.maximum(last - 1, i + 1), last)
    progress = metre[last] - metre[first]
    ok &= np.abs(progress) >= MOVED
    ends = (np.maximum(metre[1:], metre[:-1]) < TERMINAL) | (np.minimum(metre[1:], metre[:-1]) > line.length - TERMINAL)
    ok &= ~ends
    return pd.DataFrame({"row": i, "a": metre[:-1], "b": metre[1:], "seconds": seconds, "way": np.sign(progress).astype(int)})[ok]


def share(s: pd.DataFrame, segments: pd.DataFrame) -> pd.DataFrame:
    """Divides the metres and the seconds of each step among the segments crossed. A stopped bus gives all its time to one segment."""
    low, high = np.minimum(s.a, s.b).to_numpy(), np.maximum(s.a, s.b).to_numpy()
    out = []
    for k, seg in enumerate(segments.itertuples()):
        inside = np.minimum(high, seg.end) - np.maximum(low, seg.start)
        still = high - low < 1
        part = np.where(still, (low >= seg.start) & (low < seg.end), np.clip(inside, 0, None) / np.maximum(high - low, 1e-9))
        hit = part > 0
        forward = np.sign(s.b - s.a).to_numpy() * s.way.to_numpy()  # going back is noise, and is subtracted
        metres, seconds = (high - low) * part * forward, s.seconds.to_numpy() * part
        out.append(pd.DataFrame({"row": s.row.to_numpy()[hit], "way": s.way.to_numpy()[hit], "segment": k, "metres": metres[hit], "seconds": seconds[hit]}))
    return pd.concat(out, ignore_index=True)


def local(seen_at: pd.Series) -> pd.Series:
    return seen_at.dt.tz_localize("UTC").dt.tz_convert(ZONE).dt.tz_localize(None)


def total(d: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    g = d.groupby(by, as_index=False).agg(km=("metres", "sum"), hours=("seconds", "sum"), buses=("vehicle", "nunique"))
    return g.assign(km=(g.km / 1000).round(3), hours=(g.hours / 3600).round(4))


def corridors(d: pd.DataFrame, points: np.ndarray, paths: pd.DataFrame, stations: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tables by segment and by corridor. A step belongs to the first axis that contains it, so shared roads count once."""
    taken, out = np.zeros(len(d), bool), []
    for (corridor, piece), path in paths.groupby(["corridor", "piece"], sort=False):
        line = axis(path)
        s = steps(d, line, points)
        s = s[~taken[s.row]]
        taken[s.row] = True
        x = share(s, cuts(stations[(stations.corridor == corridor) & (stations.piece == piece)], line.length))
        out.append(x.assign(corridor=corridor, piece=piece))
    x = pd.concat(out, ignore_index=True)
    when = d.local.iloc[x.row]
    x["day"], x["hour"], x["vehicle"] = when.dt.strftime("%Y-%m-%d").to_numpy(), when.dt.hour.to_numpy(), d.vehicle.to_numpy()[x.row]
    x["group"] = pd.util.hash_array(x.vehicle.to_numpy(object)) % GROUPS
    return total(x, ["day", "hour", "corridor", "piece", "segment", "way"]), total(x, ["day", "hour", "corridor", "way", "group"])


def lines(d: pd.DataFrame, points: np.ndarray, shapes: pd.DataFrame) -> pd.DataFrame:
    """Speed of each line on its own path, to compare with the timetable."""
    out = []
    for (line, direction), path in shapes.groupby(["line", "direction"]):
        mine = (d.line == line).to_numpy()
        if mine.sum() < 2:
            continue
        s = steps(d[mine], axis(path), points[mine])
        s = s[s.way > 0]  # the path has a direction, so the bus that comes back is on the other path
        rows = np.flatnonzero(mine)[s.row]
        when = d.local.iloc[rows]
        out.append(pd.DataFrame({"line": line, "direction": direction, "day": when.dt.strftime("%Y-%m-%d").to_numpy(), "hour": when.dt.hour.to_numpy(),
                                 "vehicle": d.vehicle.to_numpy()[rows], "metres": (s.b - s.a).to_numpy(), "seconds": s.seconds.to_numpy()}))
    return total(pd.concat(out), ["day", "hour", "line", "direction"])


def network(city: str) -> dict[str, pd.DataFrame]:
    folder = ROOT / "data" / "network" / city
    text = {"piece": str, "line": str}
    tables = {n: pd.read_csv(folder / f"{n}.csv", dtype=text) for n in ("stations", "timetable")}
    return {"paths": pd.read_parquet(folder / "corridors.parquet"), "lines": pd.read_parquet(folder / "lines.parquet"), **tables}


def measure(d: pd.DataFrame, net: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    d = d.assign(local=local(d.seen_at))
    points = to_metres(d.lat, d.lon)
    segment, corridor = corridors(d, points, net["paths"], net["stations"])
    return {"segment": segment, "corridor": corridor, "line": lines(d, points, net["lines"]), "clock": clock(d)}


def clock(d: pd.DataFrame) -> pd.DataFrame:
    """Hours of clock covered by the collection: an hour collected for 30 minutes counts as 0.5."""
    minute = d.local.dt.floor("min").drop_duplicates()
    g = minute.groupby([minute.dt.strftime("%Y-%m-%d").rename("day"), minute.dt.hour.rename("hour")]).size()
    return (g / 60).rename("hours").reset_index()


def best_of(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    seen = new.groupby("hour").hours.sum()
    before = old.groupby("hour").hours.sum().reindex(seen.index).fillna(0)
    better = seen[seen > before].index
    return pd.concat([old[~old.hour.isin(better)], new[new.hour.isin(better)]], ignore_index=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("city", nargs="?", default="rio")
    city = p.parse_args().city
    tables = measure(read(ROOT / "data" / "raw" / city), network(city))
    for name, t in tables.items():
        for day, part in t.groupby("day"):
            out = ROOT / "data" / "speed" / city / day / f"{name}.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            if out.exists():  # another collection of the same day: keep, for each hour, the one that saw more
                part = best_of(pd.read_parquet(out), part)
            part.sort_values([c for c in part.columns if c not in ('km', 'hours', 'buses')]).to_parquet(out, index=False, compression="zstd")
    print(f"{city}: {tables['corridor'].km.sum():,.0f} km measured on {tables['segment'].day.nunique()} day(s)")


if __name__ == "__main__":
    main()
