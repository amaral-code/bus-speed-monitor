"""What is published must be what was calculated."""

import json
from pathlib import Path

import pytest

from analysis.run import DAYS
from dashboard.build import build

ROOT = Path(__file__).resolve().parents[1]
N = json.loads((ROOT / "results/numbers.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
MORNING = "Morning peak (6h to 9h)"
SPEED, WORST, PLAN = N["corridors"][MORNING], N["worst"][MORNING], N["plan"][MORNING]


def test_dashboard_file_is_current():
    assert json.loads((ROOT / "dashboard/data.json").read_text(encoding="utf-8")) == json.loads(json.dumps(build()))


def test_study_uses_only_its_days():
    assert N["days"] == DAYS


def test_speeds_are_possible():
    assert all(5 < v < 70 for v in SPEED.values())
    assert WORST["freed"] < WORST["buses"] < WORST["all_buses"]


@pytest.mark.parametrize(
    "text",
    [
        f"{N['km'] / 1000:.0f} thousand km",
        f"runs at {N['kmh'][MORNING]:.0f} km/h",
        f"TransBrasil runs at {SPEED['TransBrasil']:.0f} km/h and TransCarioca at {SPEED['TransCarioca']:.0f}",
        f"{WORST['km']:.0f} km in total, hold {WORST['buses']:.0f} of the {WORST['all_buses']:.0f} buses",
        f"{WORST['first']['from_station']} to {WORST['first']['to_station']}, at {WORST['first']['kmh']:.0f} km/h against {WORST['first']['typical']:.0f}",
        f"{WORST['freed']:.0f} of those buses",
        f"{PLAN['late']} of {PLAN['lines']}",
        f"Line {PLAN['worst']['line']} is the worst, {-PLAN['worst']['percent']:.0f}% slower",
    ],
)
def test_readme_numbers_come_from_the_results(text):
    assert text in README
