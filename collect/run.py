"""Collector that can run for days.

python -m collect.run rio --hours 24
python -m collect.run sao_paulo --hours 24     needs SPTRANS_TOKEN

One request a minute. A failure waits longer each time and never stops the collector. Positions already seen, or without a
valid place, are not stored. Every ten minutes one Parquet file is closed, so a crash loses ten minutes at most.
"""

import argparse
import asyncio
import csv
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiohttp
import pandas as pd

from collect.sources import COLUMNS, SOURCES, SourceError

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EVERY, FLUSH, MAX_WAIT = 60, 600, 600


class Store:
    """Keeps new positions in memory and closes one file every ten minutes."""

    def __init__(self, folder: Path, box: tuple):
        self.folder, self.box, self.last, self.rows, self.opened = folder, box, {}, [], time.monotonic()

    def add(self, rows: list[dict], now: datetime) -> int:
        south, north, west, east = self.box
        new = 0
        for r in rows:
            fresh = now - timedelta(minutes=10) <= r["seen_at"] <= now + timedelta(minutes=2)
            if fresh and south < r["lat"] < north and west < r["lon"] < east and self.last.get(r["vehicle"]) != r["seen_at"]:
                self.last[r["vehicle"]] = r["seen_at"]
                self.rows.append(r)
                new += 1
        return new

    def flush(self, now: datetime, force: bool = False) -> Path | None:
        if not self.rows or (not force and time.monotonic() - self.opened < FLUSH):
            return None
        path = self.folder / f"{now:%Y-%m-%d}" / f"{now:%H%M%S}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        df = pd.DataFrame(self.rows, columns=COLUMNS).astype({"direction": "Int8", "lat": "float64", "lon": "float64", "speed": "float32", "odometer": "float64"})
        part = path.with_suffix(".part")
        df.to_parquet(part, index=False, compression="zstd")
        part.replace(path)
        self.rows, self.opened = [], time.monotonic()
        return path


def wait_after(failures: int) -> float:
    """60 s when all is well; after failures 60, 120, 240... up to ten minutes."""
    return EVERY if failures == 0 else min(MAX_WAIT, EVERY * 2 ** (failures - 1))


def log(folder: Path, now: datetime, status: str, seen: int, new: int, seconds: float) -> None:
    path = folder / "requests.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    first = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        if first:
            out.writerow(["at", "status", "vehicles", "new", "seconds"])
        out.writerow([f"{now:%Y-%m-%dT%H:%M:%SZ}", status, seen, new, f"{seconds:.1f}"])


async def collect(name: str, hours: float, folder: Path = RAW, sleep=asyncio.sleep) -> int:
    source, end, failures, total = SOURCES[name](), time.monotonic() + hours * 3600, 0, 0
    store = Store(folder / name, source.box)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45), headers={"User-Agent": "Mozilla/5.0"}) as http:
        await source.login(http)
        while time.monotonic() < end:
            start, now = time.monotonic(), datetime.now(UTC).replace(tzinfo=None, microsecond=0)
            try:
                rows = await source.fetch(http)
                new, status, failures = store.add(rows, now), "ok", 0
                total += new
            except (aiohttp.ClientError, TimeoutError, SourceError, KeyError, ValueError) as error:
                rows, new, failures = [], 0, failures + 1
                status = f"{type(error).__name__}: {error}"[:120]
            log(folder / name, now, status, len(rows), new, time.monotonic() - start)
            store.flush(now)
            await sleep(max(0.0, wait_after(failures) - (time.monotonic() - start)))
        store.flush(datetime.now(UTC).replace(tzinfo=None), force=True)
    return total


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("source", choices=list(SOURCES))
    p.add_argument("--hours", type=float, default=24)
    a = p.parse_args()
    print(f"{asyncio.run(collect(a.source, a.hours)):,} new positions")


if __name__ == "__main__":
    main()
