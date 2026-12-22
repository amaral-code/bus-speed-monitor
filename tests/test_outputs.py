"""What is published must be what was calculated."""

import json
from pathlib import Path

import pytest

from analysis.run import DAYS, UNTIL
from dashboard.build import build

ROOT = Path(__file__).resolve().parents[1]
N = json.loads((ROOT / "results/numbers.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
MORNING, MIDDAY, AFTERNOON = "Morning peak (6h to 9h)", "Midday (10h to 15h)", "Afternoon peak (16h to 19h)"
KMH, PEAK, WORST, PLAN = N["kmh"], N["peak"], N["worst"], N["plan"][AFTERNOON]
LAST, FIRST = WORST[AFTERNOON], WORST[AFTERNOON]["first"]


def test_dashboard_file_is_current():
    assert json.loads((ROOT / "dashboard/data.json").read_text(encoding="utf-8")) == json.loads(json.dumps(build()))


def test_study_uses_only_its_days():
    assert N["days"] == DAYS and max(N["hours"]) == UNTIL - 1


def test_speeds_are_possible():
    assert all(5 < v < 70 for speeds in N["corridors"].values() for v in speeds.values())
    assert all(w["freed"] < w["buses"] < w["all_buses"] for w in WORST.values())


def test_conclusions_hold():
    assert -5 < PEAK[AFTERNOON]["same_lines"]["percent"] < 0 < PEAK[MORNING]["same_lines"]["percent"] < 5
    assert len(N["always_worst"]) == 2 and all("Terminal Alvorada" in (s["from_station"], s["to_station"]) for s in N["always_worst"])
    assert len(N["always_late"]) == PLAN["late"]  # the late lines of the afternoon are late all day


@pytest.mark.parametrize(
    "text",
    [
        f"{N['km'] / 1000:.0f} thousand km",
        f"{KMH[MORNING]:.0f} km/h in the morning peak, {KMH[MIDDAY]:.0f} at midday and {KMH[AFTERNOON]:.0f} in the afternoon peak",
        f"the afternoon peak is {-PEAK[AFTERNOON]['same_lines']['percent']:.0f}% slower than midday and the morning peak is {PEAK[MORNING]['same_lines']['percent']:.0f}% faster",
        f"hold {LAST['buses']:.0f} of the {LAST['all_buses']:.0f} buses that run in the afternoon peak**, and {WORST[MORNING]['buses']:.0f} of {WORST[MORNING]['all_buses']:.0f} in the morning",
        f"{LAST['freed']:.0f} of the {LAST['buses']:.0f} would be free",
        f"{FIRST['from_station']} to {FIRST['to_station']}, at {FIRST['kmh']:.0f} km/h against {FIRST['typical']:.0f} in the whole {FIRST['corridor']}",
        "Lines {}, {} and {} are more than 10% slower".format(*N["always_late"]),
        f"other {PLAN['lines'] - PLAN['late']} lines",
        f"covers {100 * PEAK[AFTERNOON]['same_lines']['share_of_hours']:.0f}% of the bus-hours",
        f"{PEAK[AFTERNOON]['proven']} of {PEAK[AFTERNOON]['compared']} are slower in the afternoon peak",
        f"seguram {LAST['buses']:.0f} dos {LAST['all_buses']:.0f} ônibus",
    ],
)
def test_readme_numbers_come_from_the_results(text):
    assert text in README
