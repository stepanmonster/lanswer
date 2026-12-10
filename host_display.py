"""LANswer read-only host display entry point.

Run with:
    python host_display.py [--host HOST] [--port PORT]
"""

from __future__ import annotations

import argparse
import logging

from client.ui.host_display import run_host_display
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT


def _port(value: str) -> int:
    """argparse type that rejects values outside the TCP port range."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def build_parser() -> argparse.ArgumentParser:
    """Build the host display argument parser."""
    parser = argparse.ArgumentParser(
        prog="host_display.py",
        description="Run the LANswer read-only host display.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_CLIENT_HOST,
        help=f"server address to connect to (default: {DEFAULT_CLIENT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"server port to connect to (default: {DEFAULT_PORT})",
    )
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
