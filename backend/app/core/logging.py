import logging
import sys


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structured stdout logging for API and queue watcher processes."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
