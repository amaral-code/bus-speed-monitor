# Data dictionary

## Versioned: `data/speed/rio/<day>/`

| File | One row per | Columns |
|---|---|---|
| `segment.parquet` | hour, stretch and direction | `corridor`, `piece` (part of the corridor), `segment` (order on the path), `way` (1 = direction of the path, -1 = back), `km`, `hours`, `buses` (different vehicles) |
| `corridor.parquet` | hour, corridor, direction and group of vehicles | `group` (0 to 19, for the intervals), `km`, `hours`, `buses` |
| `line.parquet` | hour, line and direction | `line`, `direction` (as in the GTFS), `km`, `hours`, `buses` |
| `clock.parquet` | hour | `hours` = part of that hour with collection |

Speed is always `km / hours`. Times are in Brasília time.

## Versioned: `data/network/<city>/`

`corridors.parquet` and `lines.parquet` (paths), `stations.csv` (order and metre of each station), `timetable.csv` (planned speed and interval by line and time of day). Made from the GTFS by `collect/network.py`.

## Not versioned: `data/raw/rio/`

`<day>/*.parquet` with `vehicle`, `line`, `lat`, `lon`, `seen_at` (UTC) and the other fields of the feed; `requests.csv` with the time, result, number of vehicles, number of new positions and seconds of each request.

## `results/`

| File | Content |
|---|---|
| `numbers.json` | Every number of the README |
| `corridor_by_hour.csv` | Speed by corridor and hour |
| `segments.csv` | Speed of each stretch, `typical` speed of the corridor, `buses` in it at any time and `buses_freed` at the typical speed |
| `against_timetable.csv` | Each line against the plan; `percent` below zero = slower than planned |
| `peak_effect.csv` | Peak against midday, with 95% interval (when both were collected) |
