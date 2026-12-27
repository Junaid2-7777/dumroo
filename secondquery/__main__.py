"""Run the full clinical workflow in a single command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import closing, nullcontext
from pathlib import Path

import uvicorn

from .api import create_app
from .audit import operator_report
from .history_test import history_test
from .ingest import IngestionError
from .ledger import IntegrityError
from .query import OFFICIAL
from .runtime import InUse, check_locations, loopback, operator_lease
from .study import ROLES, demonstration, prepare, save_json, save_text


def _progress(message: str) -> None:
    print(f"  {message}…", file=sys.stderr, flush=True)


class SafeArguments(argparse.ArgumentParser):
    """Do not echo unknown fields, option values or filesystem paths."""

    def error(self, message):
        self.exit(
            2, json.dumps({"status": "invalid", "check": "Check options with --help."}) + "\n"
        )


def _invalidate(root: Path):
    marker = root / "secondquery.workspace"
    if marker.is_symlink():
        raise IntegrityError("Unsafe workspace marker")
    if marker.exists():
        if not marker.is_file() or marker.read_bytes() != b"Second Query v1\n":
            raise IntegrityError("Unknown workspace marker")
    else:
        # A filename alone is insufficient evidence of legacy ownership.
        audit = root / "audit.json"
        if not audit.is_file() or audit.is_symlink():
            return
        try:
            legacy = json.loads(audit.read_text(encoding="utf-8"))
        except (ValueError, RecursionError):
            return
        if not isinstance(legacy, dict):
            return
        digest = legacy.get("input_sha256")
        if not (
            isinstance(digest, str)
            and len(digest) == 64
            and all(c in "0123456789abcdef" for c in digest)
            and (root / (digest + ".duckdb")).is_file()
            and isinstance(legacy.get("files"), dict)
            and set(legacy["files"]) == set(ROLES)
            and legacy.get("reference") == {"same_members": True, "same_index_dates": True}
        ):
            return
    for name in ("receipt.json", "audit.json"):
        save_json(root / name, {"status": "unavailable"})
    if (root / "audit.html").exists():
        save_text(
            root / "audit.html",
            "<!doctype html><title>Study unavailable</title>"
            "<p>The last import did not complete. No current report is available.</p>",
        )


def run(args) -> int:
    root = args.state
    check_locations(args.data, root)
    interactive = not args.no_serve and sys.stderr.isatty()
    with loopback(args.port) if not args.no_serve else nullcontext() as sock, operator_lease(root):
        # A failed refresh must not leave prior operator reports looking current.
        # Invalidate only known reports in an existing workspace under its lease.
        _invalidate(root)
        for role in ROLES:
            path = args.data / f"{role}.csv"
            if not path.is_file() or path.is_symlink():
                raise IngestionError(f"{role}: expected a regular source file.")
        with closing(
            prepare(
                args.data,
                root,
                shift=not args.no_shift,
                progress=_progress if interactive else None,
            )
        ) as study:
            save_text(root / "audit.html", operator_report(study.report))
            result = {"study": study.count(OFFICIAL), "checks": study.checks}
            if args.demo:
                result["lab"] = demonstration(args.data)
                result["history_test"] = history_test(args.data)
            save_json(root / "receipt.json", result)
            print(json.dumps(result, ensure_ascii=True), flush=True)
            if args.demo and not (result["lab"]["verified"] and result["history_test"]["verified"]):
                return 2
            if sock is not None:
                server = uvicorn.Server(
                    uvicorn.Config(
                        create_app(study, args.data),
                        host="127.0.0.1",
                        port=args.port,
                        access_log=False,
                        log_level="critical",
                        proxy_headers=False,
                    )
                )
                print(f"Open Second Query at http://127.0.0.1:{args.port}", flush=True)
                print("The workspace contains audit.html for local operator review.", flush=True)
                server.run(sockets=[sock])
                if not server.started:
                    return 2
    return 0


def main() -> int:
    parser = SafeArguments(
        description="Second Query · synthetic clinical counts", allow_abbrev=False
    )
    parser.add_argument(
        "--data", required=True, type=Path, help="Folder with the four supplied CSVs"
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path(".secondquery"),
        help="Private local working directory shared by all study users",
    )
    parser.add_argument("--port", type=int, default=8765, help="Loopback port (default 8765)")
    parser.add_argument("--no-serve", action="store_true", help="Report the study result and exit")
    parser.add_argument(
        "--demo", action="store_true", help="Also run both isolated privacy examples"
    )
    parser.add_argument("--no-shift", action="store_true", help="Reference comparison mode")
    args = parser.parse_args()
    if os.name == "posix":
        os.umask(0o077)
    try:
        return run(args)
    except InUse as error:
        message = str(error)
    except IngestionError as error:
        # Identify only the fixed file role. No exception or source text is echoed.
        role = str(error).partition(":")[0]
        message = (
            f"Check {role}.csv for missing columns, malformed records or invalid dates."
            if role in ROLES
            else "Check the four input files and available memory."
        )
    except IntegrityError as error:
        message = (
            "Changed files overlap an existing study. Preserve the workspace and review the snapshot."
            if str(error) == "Overlapping snapshot requires review"
            else "Check study integrity and preserve the original workspace key and release history."
        )
    except (OSError, ValueError):
        message = "Check input layout, local state and file permissions."
    except Exception:
        message = "Study processing failed. No new result is available."
    print(json.dumps({"status": "unavailable", "check": message}))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
