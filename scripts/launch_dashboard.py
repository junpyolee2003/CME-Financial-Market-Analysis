from pathlib import Path
import sys
import argparse
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.dashboard.common import load_config
from src.dashboard.launcher import launch, stop, report_error


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--stop",action="store_true")
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    try:
        if args.stop:
            time.sleep(1)
            stop(load_config())
        else:
            url=launch(load_config(),open_browser=not args.no_browser)
            if sys.stdout:
                print(url)
        return 0
    except Exception as error:
        if args.no_browser:
            raise
        report_error(error)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
