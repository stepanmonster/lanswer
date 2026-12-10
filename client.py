"""LANswer client entry point.

Run with:
    python client.py [--host HOST] [--port PORT]

Parses optional default server flags and launches the Tkinter client UI.
"""

from __future__ import annotations

import argparse
import logging

from client.ui.app import run_client
from common.config import DEFAULT_CLIENT_HOST, DEFAULT_PORT

LOGGER = logging.getLogger(__name__)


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
    """Build the client argument parser (kept separate for easy testing)."""
    parser = argparse.ArgumentParser(
        prog="client.py",
        description="Run the LANswer quiz client.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_CLIENT_HOST,
        help=f"server address to prefill (default: {DEFAULT_CLIENT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"server port to prefill (default: {DEFAULT_PORT})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and launch the Tkinter quiz client."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    return run_client(host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
