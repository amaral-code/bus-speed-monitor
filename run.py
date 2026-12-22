"""One command: collect for a while, measure, study and dashboard.

python run.py --minutes 30      without a collection of your own, use --minutes 0 to rebuild from the stored tables
"""

import argparse
import asyncio
import sys

from analysis import run as study
from analysis import speed
from collect.run import collect
from dashboard import build

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--minutes", type=float, default=30)
    minutes = p.parse_args().minutes
    if minutes > 0:
        print(f"collecting for {minutes:g} minutes", flush=True)
        asyncio.run(collect("rio", minutes / 60))
        sys.argv = sys.argv[:1]
        speed.main()
    study.main()
    build.main()
