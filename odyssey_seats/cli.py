import argparse
import sys
import time

from .config import Config
from .monitor import run_once


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitor AMC Metreon for newly open Odyssey seats")
    parser.add_argument("--once", action="store_true", help="scan once instead of polling forever")
    args = parser.parse_args()
    try:
        config = Config.from_env()
    except ValueError as exc:
        parser.error(str(exc))

    if args.once:
        return run_once(config)

    print(
        f"Watching {config.movie_title!r} at AMC Metreon every "
        f"{config.poll_seconds}s (rows > {config.min_row_exclusive})."
    )
    while True:
        try:
            run_once(config)
        except Exception as exc:
            print(f"Scan failed: {exc}", file=sys.stderr)
        try:
            time.sleep(config.poll_seconds)
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
