"""Corridors, stations and official timetable, taken from the GTFS of each city.

python -m collect.network rio             writes data/network/rio/ (small files, versioned)
python -m collect.network sao_paulo

Each corridor is one line on the map: the path of a bus that stops at every station. Positions of all buses are projected on it.
"""

import argparse
import io
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NETWORK, RAW = ROOT / "data" / "network", ROOT / "data" / "raw"
MIRROR = "https://storage.googleapis.com/storage/v1/b/mdb-latest/o/br-sao-paulo-sao-paulo-transporte-sptrans-gtfs-8.zip?alt=media"  # SPTrans asks for a login; Mobility Database keeps a copy
GTFS = {"rio": "https://dados.mobilidade.rio/gtfs/schedule", "sao_paulo": MIRROR}
# corridor -> pieces (line that stops everywhere, direction), in order of priority where two share the same road
CORRIDORS = {
    "rio": {
        "TransOeste": [("22", 0), ("11", 0), ("17", 1)],
        "TransCarioca": [("35", 1), ("42", 1)],
        "TransOlímpica": [("51", 0)],
        "TransBrasil": [("60", 0), ("70", 0)],
    },
    "sao_paulo": {
        "Expresso Tiradentes": [("5105-10", 0)],
        "Santo Amaro / 9 de Julho": [("6450-10", 0)],
        "Pirituba / Lapa / Centro": [("8400-10", 0)],
    },
}


def seconds(clock: pd.Series) -> pd.Series:
    """'25:10:00' is ten past one of the next day."""
    p = clock.str.split(":", expand=True).astype(int)
    return p[0] * 3600 + p[1] * 60 + p[2]


def lines_of(city: str, routes: pd.DataFrame) -> pd.DataFrame:
    """Rio: every line of the BRT operator that runs in the corridors. São Paulo: the lines that define the corridors."""
    if city == "rio":
        return routes[(routes.agency_id == "20001") & ((routes.route_type != "700") | routes.route_short_name.isin(["67", "68"]))]
    return routes[routes.route_id.isin([line for pieces in CORRIDORS[city].values() for line, _ in pieces])]


def load(path: Path, city: str) -> dict[str, pd.DataFrame]:
    with zipfile.ZipFile(path) as z:
        t = {n: pd.read_csv(z.open(f"{n}.txt"), dtype=str) for n in ("routes", "trips", "frequencies", "stops", "shapes")}
        routes = lines_of(city, t["routes"])
        trips = t["trips"].merge(routes[["route_id", "route_short_name"]].rename(columns={"route_short_name": "line"}), on="route_id")
        if city == "sao_paulo":
            trips["line"] = trips.route_id  # the name shown to the public, as in the API
        wanted = trips.trip_id.to_frame()  # noqa: F841 (read by DuckDB)
        text = path.with_name("stop_times.txt")
        text.write_bytes(z.read("stop_times.txt"))
    st = duckdb.sql(f"select s.* from read_csv('{text.as_posix()}', all_varchar=true) s join wanted using (trip_id)").df()
    text.unlink()
    shapes = t["shapes"][t["shapes"].shape_id.isin(trips.shape_id)]
    return {"trips": trips, "stops": t["stops"], "shapes": shapes, "frequencies": t["frequencies"][t["frequencies"].trip_id.isin(trips.trip_id)], "stop_times": st}


def shape(t: dict[str, pd.DataFrame], shape_id: str) -> pd.DataFrame:
    s = t["shapes"][t["shapes"].shape_id == shape_id]
    return pd.DataFrame({"order": s.shape_pt_sequence.astype(int), "lat": s.shape_pt_lat.astype(float), "lon": s.shape_pt_lon.astype(float)}).sort_values("order")


def metres_along(path: pd.DataFrame) -> np.ndarray:
    x, y = path.lon.to_numpy() * 111320 * np.cos(np.radians(path.lat.mean())), path.lat.to_numpy() * 110600
    return np.concatenate([[0], np.hypot(np.diff(x), np.diff(y)).cumsum()])


def nearest(path: pd.DataFrame, along: np.ndarray, lat: np.ndarray, lon: np.ndarray, ahead: float = 6000) -> np.ndarray:
    """Metres along the path of each stop, in order. Looks only a few kilometres ahead, because paths may cross themselves."""
    out, at = [], 0.0
    for y, x in zip(lat, lon, strict=True):
        far = np.hypot((path.lon.to_numpy() - x) * 111320 * np.cos(np.radians(y)), (path.lat.to_numpy() - y) * 110600)
        far[(along < at) | (along > at + ahead)] = np.inf
        at = along[int(far.argmin())] if np.isfinite(far).any() else at
        out.append(at)
    return np.array(out)


def timetable(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Speed and interval between buses that the city planned, by line, direction, type of day and time window."""
    st = t["stop_times"].assign(second=lambda d: seconds(d.arrival_time))
    trip = st.groupby("trip_id").second.agg(["max", "min"])
    length = {s: metres_along(shape(t, s))[-1] for s in t["trips"].shape_id.unique()}
    d = t["frequencies"].merge(t["trips"], on="trip_id").merge((trip["max"] - trip["min"]).rename("duration"), left_on="trip_id", right_index=True)
    d["metres"] = d.shape_id.map(length)
    d = d[d.duration > 0]
    out = pd.DataFrame({"line": d.line, "direction": d.direction_id.astype(int), "service": d.service_id.str[0], "from_second": seconds(d.start_time), "to_second": seconds(d.end_time),
                        "headway": d.headway_secs.astype(int), "km": (d.metres / 1000).round(2), "minutes": (d.duration / 60).round(1), "kmh": (3.6 * d.metres / d.duration).round(2),
                        "shape_id": d.shape_id})
    return out.sort_values(["line", "direction", "service", "from_second"]).reset_index(drop=True)


def main_shape(table: pd.DataFrame, line: str, direction: int) -> str:
    """The path used on a working day at noon, when every station is open; for a night-only line, its first path."""
    d = table[(table.line == line) & (table.direction == direction)]
    d = d[d.service == "U"] if (d.service == "U").any() else d
    noon = d[(d.from_second <= 43200) & (d.to_second > 43200)]
    return (noon if len(noon) else d).iloc[0].shape_id


def piece(t: dict[str, pd.DataFrame], shape_id: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Path and stations of one line, cut before it comes back to a station already served (loop of the airport)."""
    path = shape(t, shape_id)
    trip = t["trips"][t["trips"].shape_id == shape_id].trip_id.iloc[0]
    st = t["stop_times"][t["stop_times"].trip_id == trip].assign(order=lambda d: d.stop_sequence.astype(int)).sort_values("order")
    names = st.stop_id.map(t["stops"].set_index("stop_id").stop_name).str.split(" :: ").str[0].str.strip()
    along = metres_along(path)
    if "shape_dist_traveled" in st:
        metre = st.shape_dist_traveled.astype(float).to_numpy()
        metre = metre / metre.max() * along[-1]
    else:  # São Paulo does not publish the distance: nearest point of the path, never going back
        place = st.stop_id.map(t["stops"].set_index("stop_id").stop_lat).astype(float), st.stop_id.map(t["stops"].set_index("stop_id").stop_lon).astype(float)
        metre = nearest(path, along, place[0].to_numpy(), place[1].to_numpy())
    stations = pd.DataFrame({"order": st.order.to_numpy(), "station": names.to_numpy(), "metre": metre.round(0)})
    again = stations.station.duplicated().to_numpy()
    if again.any():
        stations = stations[: int(np.argmax(again))]
        path = path[along <= stations.metre.iloc[-1] + 1]
    return path, stations


def build(t: dict[str, pd.DataFrame], city: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    table = timetable(t)
    paths, stations, lines = [], [], []
    for corridor, pieces in CORRIDORS[city].items():
        for line, direction in pieces:
            path, st = piece(t, main_shape(table, line, direction))
            paths.append(path.assign(corridor=corridor, piece=line))
            stations.append(st.assign(corridor=corridor, piece=line))
    for line, direction in table[["line", "direction"]].drop_duplicates().itertuples(index=False):
        lines.append(shape(t, main_shape(table, line, direction)).assign(line=line, direction=direction))
    return pd.concat(paths), pd.concat(stations)[["corridor", "piece", "order", "station", "metre"]], pd.concat(lines), table.drop(columns="shape_id")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("city", choices=list(GTFS), nargs="?", default="rio")
    city = p.parse_args().city
    RAW.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(GTFS[city], headers={"User-Agent": "Mozilla/5.0"}), timeout=120) as r:
        body = r.read()
    zipfile.ZipFile(io.BytesIO(body)).testzip()
    path = RAW / f"gtfs_{city}.zip"
    path.write_bytes(body)
    paths, stations, lines, table = build(load(path, city), city)
    out = NETWORK / city
    out.mkdir(parents=True, exist_ok=True)
    for df, name in ((paths, "corridors"), (lines, "lines")):
        df.assign(lat=df.lat.round(6), lon=df.lon.round(6)).astype({"order": np.int32}).to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
    stations.to_csv(out / "stations.csv", index=False, lineterminator="\n")
    table.to_csv(out / "timetable.csv", index=False, lineterminator="\n")
    print(f"{city}: {paths.corridor.nunique()} corridors, {len(stations)} stations, {table.line.nunique()} lines")


if __name__ == "__main__":
    main()
