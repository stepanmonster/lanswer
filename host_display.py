"""LANswer read-only host display entry point.

Run with:
    python host_display.py [--host HOST] [--port PORT]
"""

from __future__ import annotations

import argparse
import logging

from client import build_parser as _build_client_parser
from client.ui.host_display import run_host_display


def build_parser() -> argparse.ArgumentParser:
    """Build the host display argument parser."""
    parser = _build_client_parser()
    parser.prog = "host_display.py"
    parser.description = "Run the LANswer read-only host display."
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and launch the read-only host display."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    return run_host_display(host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
