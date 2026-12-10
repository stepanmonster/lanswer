"""LANswer server entry point.

Run with:
    python server.py [--host HOST] [--port PORT] [--min-players N]
                     [--questions PATH] [--verbose]

This entry point owns argument parsing, configuration validation, and logging
setup. ``server.app.ServerApp`` provides the listener, host console, clean
shutdown, and game-loop orchestration; game rules live in ``server.game`` and
``server.questions``.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from common.config import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_QUESTIONS_PATH,
    MIN_PLAYERS,
    ServerConfig,
)
from server.app import ServerApp
from server.questions import QuestionBankError


def _port(value: str) -> int:
    """argparse type that rejects values outside the TCP port range."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def _positive_int(value: str) -> int:
    """argparse type for counts that must be at least one."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Build the server argument parser (kept separate for easy testing)."""
    parser = argparse.ArgumentParser(
        prog="server.py",
        description="Run the LANswer quiz server and host console.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"interface to bind (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"TCP port to listen on (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--min-players",
        type=_positive_int,
        default=MIN_PLAYERS,
        help=f"players required before the host can start (default: {MIN_PLAYERS})",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=DEFAULT_QUESTIONS_PATH,
        help=f"question bank JSON file (default: {DEFAULT_QUESTIONS_PATH})",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="enable debug-level logging",
    )
    return parser


def configure_logging(verbose: bool) -> None:
    """Configure process-wide logging once, at the entry point."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, validate configuration, and run the server console."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)

    config = ServerConfig(
        host=args.host,
        port=args.port,
        min_players=args.min_players,
        questions_path=args.questions,
    )
    errors = config.validation_errors()
    if errors:
        for error in errors:
            print(f"Configuration error: {error}", file=sys.stderr)
        return 2

    try:
        app = ServerApp(config)
    except QuestionBankError as exc:
        print(f"Question bank error: {exc}", file=sys.stderr)
        return 2
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
