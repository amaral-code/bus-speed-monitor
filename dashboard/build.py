"""Writes dashboard/data.json with every day collected. It is the only file the page reads."""

import json

import numpy as np
import pandas as pd
import shapely
import shapely.ops

from analysis.run import CITY, ENOUGH, WORST, summary
from analysis.speed import ROOT, axis, network

OUT = ROOT / "dashboard" / "data.json"
KMH = {"d": 0, "suf": " km/h"}
ORDER = ["TransOeste", "TransCarioca", "TransOlímpica", "TransBrasil"]
PLACES = {"Santa Cruz": ("Santa Cruz", "start", 1500), "Campo Grande": ("Campo Grande", "middle", 1100), "Terminal Alvorada": ("Alvorada", "middle", -1300), "Terminal Jardim Oceânico": ("Jardim Oceânico", "end", -1300),
          "Terminal Deodoro": ("Deodoro", "middle", 1100), "Terminal Gentileza": ("Gentileza", "end", 1400), "Galeão - Tom Jobim 1": ("Galeão", "middle", 1100), "Madureira - Manaceia": ("Madureira", "end", -1300), "Pontal": ("Pontal", "middle", -1300)}

MINOR = {"Campo Grande", "Jardim Oceânico", "Madureira", "Pontal"}  # not written on small screens


def title(r) -> str:
    return f"{r.from_station} – {r.to_station}"


def geometry(net: dict, names: pd.DataFrame) -> tuple[dict, list, list, tuple]:
    """Each segment as a line on a flat map, in metres from the corner, and a few names of places."""
    lines, places = {}, []
    for (corridor, piece), path in net["paths"].groupby(["corridor", "piece"], sort=False):
        line = axis(path)
        for r in names[(names.corridor == corridor) & (names.piece == piece)].itertuples():
            lines[corridor, piece, r.segment] = shapely.get_coordinates(shapely.simplify(shapely.ops.substring(line, r.start, r.end), 25))
            for station, metre in ((r.from_station, r.start), (r.to_station, r.end)):
                if station in PLACES and station not in {p[0] for p in places}:
                    places.append((station, *shapely.get_coordinates(line.interpolate(metre))[0]))
    every = np.vstack(list(lines.values()))
    west, south, east, north = *every.min(axis=0), *every.max(axis=0)
    flat = {k: " ".join(f"{x - west:.0f},{north - y + 1500:.0f}" for x, y in v) for k, v in lines.items()}
    marks = [{"x": round(x - west), "y": round(north - y + 1500 - PLACES[s][2]), "t": PLACES[s][0], "a": PLACES[s][1], "minor": PLACES[s][0] in MINOR} for s, x, y in places]
    return flat, marks, [round(east - west), round(north - south + 3000)]


def way(r) -> str:
    return title(r) if r.way > 0 else f"{r.to_station} – {r.from_station}"


def build() -> dict:
    s, net = summary(), network(CITY)
    flat, marks, box = geometry(net, s["names"])
    latest = s["periods"][-1] if not any("peak" in p for p in s["periods"]) else [p for p in s["periods"] if "peak" in p][-1]
    top, plan, kmh = s["segments"][latest].head(WORST), s["plan"][latest], s["all_by_period"].set_index("period").kmh
    hours = sorted(h for h in s["by_hour"].hour.unique() if s["by_hour"][s["by_hour"].hour == h].hours.sum() >= 10)
    by_hour = s["by_hour"].pivot(index="hour", columns="corridor", values="kmh").reindex(hours)
    first = top.iloc[0]

    def roads(p: str) -> dict:
        g = s["segments"][p]
        both = g.groupby(["corridor", "piece", "segment"]).agg(km=("km", "sum"), hours=("hours", "sum"))
        each = {(r.corridor, r.piece, r.segment, r.way): r for r in g.itertuples()}
        out = []
        for r in s["names"].itertuples():
            k = (r.corridor, r.piece, r.segment)
            notes = [f"to {(r.to_station if w > 0 else r.from_station)}: {each[*k, w].kmh:.0f} km/h" for w in (1, -1) if (*k, w) in each]
            out.append({"xy": flat[k], "v": round(both.km[k] / both.hours[k], 1) if k in both.index else None, "label": f"{r.corridor}: {title(r)}", "notes": notes})
        return {"box": box, "roads": out, "places": marks}

    def heat(c: str) -> dict:
        g = s["segment_hour"][s["segment_hour"].corridor == c]
        z = g.pivot(index=["piece", "segment"], columns="hour", values="kmh")
        rows = s["names"][s["names"].corridor == c]
        z = z.reindex(index=pd.MultiIndex.from_frame(rows[["piece", "segment"]]), columns=hours)
        return {"rows": [title(r)[:44] for r in rows.itertuples()], "cols": [f"{h}h" for h in hours], "z": [[None if pd.isna(v) else round(v, 1) for v in line] for line in z.to_numpy()]}

    days = s["days"]
    span = days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}, {len(days)} days"
    return {
        "title": "How fast are the bus corridors of Rio?",
        "question": "The operator decides which stretches of the corridors to fix first. The metric is the speed of the bus, and how many buses are held by slow stretches.",
        "answer": f"In the {latest.split(' (')[0].lower()}, buses run at {kmh[latest]:.0f} km/h. The slowest stretch for its corridor is {way(first)}, at {first.kmh:.0f} km/h. The five worst stretches hold {top.buses.sum():.0f} buses; at the usual speed of their corridors, {top.buses_freed.sum():.0f} of them would be free to run more trips.",
        "kpis": [
            {"label": "Speed, " + latest.split(" (")[0].lower(), "value": f"{kmh[latest]:.0f} km/h", "note": "all corridors, stops included"},
            {"label": "Distance measured", "value": f"{s['km'] / 1000:,.1f}k km", "note": span},
            {"label": "Buses held in five stretches", "value": f"{top.buses.sum():.0f}", "note": f"of {s['segments'][latest].buses.sum():.0f} running, {latest.split(' (')[0].lower()}"},
            {"label": "Lines slower than planned", "value": f"{(plan.percent < -10).sum()} of {len(plan)}", "note": "10% or more below the timetable"},
        ],
        "filters": [{"key": "when", "label": "Period", "options": s["periods"], "value": latest}, {"key": "corridor", "label": "Corridor", "options": ORDER, "value": "TransCarioca"}],
        "charts": [
            {"title": "Speed on the map", "subtitle": "Average of both directions, stops included. The stronger the colour, the slower", "type": "roads", "wide": True, "by": "when", "format": KMH, "min": 10, "max": 50, "data": {p: roads(p) for p in s["periods"]},
             "note": f"Grey: less than {ENOUGH} hours of buses measured. TransOeste runs along the coast, TransCarioca to the airport, TransOlímpica to Deodoro and TransBrasil to the centre."},
            {"title": "Speed by hour", "subtitle": "Distance over time, both directions", "type": "line", "format": KMH, "data": {"x": [f"{h}h" for h in hours], "series": [{"name": c, "y": [None if pd.isna(v) else round(v, 1) for v in by_hour[c]]} for c in ORDER]}},
            {"title": "Measured and planned", "subtitle": "Speed of the 12 busiest lines, against the city's timetable", "type": "bar", "by": "when", "format": KMH,
             "data": {p: {"names": ["Measured", "Timetable"], "rows": [{"label": f"Line {r.line}", "v": [round(r.kmh, 1), round(r.plan, 1)]} for r in g.sort_values("hours", ascending=False).head(12).sort_values("percent").itertuples()]} for p, g in s["plan"].items()},
             "note": "300 metres at each end of the line are left out of the measure, where buses wait. The timetable includes them, so a small advantage of the measure is expected."},
            {"title": "Every stretch, hour by hour", "subtitle": "The stronger the colour, the faster", "type": "heat", "wide": True, "by": "corridor", "format": KMH, "min": 10, "max": 50, "data": {c: heat(c) for c in ORDER}},
            {"title": "Where to act first", "subtitle": "Stretches that hold more buses than they would at the usual speed of their corridor", "type": "table", "wide": True, "by": "when",
             "data": {p: {"cols": ["Stretch and direction", "Corridor", "Speed", "Corridor", "Buses held", "Freed"], "rows": [[way(r), r.corridor, round(r.kmh, 1), round(r.typical, 1), round(r.buses, 1), round(r.buses_freed, 1)] for r in g.head(12).itertuples()],
                          "formats": [{}, {}, KMH, KMH, {"d": 1}, {"d": 1}]} for p, g in s["segments"].items()}},
        ],
        "source": f"GPS positions of the city of Rio de Janeiro, one request a minute, and the city's timetable (GTFS). Days: {span}. Collected on working days by a scheduled job.",
        "repo": "https://github.com/amaral-code/bus-speed-monitor",
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print("dashboard/data.json written")


if __name__ == "__main__":
    main()
