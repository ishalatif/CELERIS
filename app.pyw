"""Console-free Windows GUI entrypoint for Celeris."""

import sys
from pathlib import Path

from shrinker.logging_config import configure_logging
from shrinker.ui import launch_app


def main() -> None:
    configure_logging()
    initial_files = [Path(arg) for arg in sys.argv[1:]]
    launch_app(initial_files=initial_files)


if __name__ == "__main__":
    main()
