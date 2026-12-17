from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from codex_usage import __version__
from codex_usage.repository import UsageRepository
from codex_usage.service import UsageService


def _add_overrides(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--codex-home", dest="codex_home_override")
    parser.add_argument("--cache-dir", dest="cache_dir_override")
    parser.add_argument("--timezone", dest="timezone_override")
    parser.add_argument("--pretty", dest="pretty_override", action="store_true", default=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codex-usage", description="Read local Codex session and daily usage.")
    parser.add_argument("--codex-home", default=os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    parser.add_argument("--cache-dir")
    parser.add_argument("--timezone", default=os.environ.get("CODEX_USAGE_TIMEZONE"))
    parser.add_argument("--pretty", action="store_true")
    parser.add_argument("--version", action="version", version=f"agents-usage-statusbar {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    sessions = commands.add_parser("sessions")
    _add_overrides(sessions)
    sessions.add_argument("--limit", type=int, default=30)
    sessions.add_argument("--include-children", action="store_true")
    session = commands.add_parser("session")
    _add_overrides(session)
    session.add_argument("--thread-id")
    session.add_argument("--include-children", action="store_true")
    daily = commands.add_parser("daily")
    _add_overrides(daily)
    daily.add_argument("--days", type=int, default=14)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.codex_home = args.codex_home_override or args.codex_home
    args.cache_dir = args.cache_dir_override or args.cache_dir
    args.timezone = args.timezone_override or args.timezone
    args.pretty = args.pretty or args.pretty_override
    try:
        repository = UsageRepository(Path(args.codex_home), cache_dir=Path(args.cache_dir) if args.cache_dir else None, timezone=args.timezone)
        service = UsageService(repository)
        if args.command == "sessions":
            result = service.list_sessions(args.limit, args.include_children)
        elif args.command == "session":
            result = service.get_session_usage(args.thread_id, args.include_children)
        else:
            result = service.get_daily_usage(args.days)
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2 if args.pretty else None, separators=None if args.pretty else (",", ":"))
        sys.stdout.write("\n")
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
