"""Run the full clinical workflow in a single command."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import uvicorn

from .api import create_app
from .ledger import IntegrityError
from .query import OFFICIAL
from .study import demonstration, prepare, save_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Second Query · synthetic clinical counts")
    parser.add_argument(
        "--data", required=True, type=Path, help="Folder with the four supplied CSVs"
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path(".secondquery"),
        help="Private local working directory shared by all study users",
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-serve", action="store_true", help="Report the study result and exit")
    parser.add_argument("--demo", action="store_true", help="Also run the isolated privacy lab")
    parser.add_argument("--no-shift", action="store_true", help="Reference comparison mode")
    args = parser.parse_args()
    if os.name == "posix":
        os.umask(0o077)
    study = None
    try:
        # A failed refresh must not leave a prior answer looking current.
        # Replace only reports inside an existing study workspace.
        if (args.state / "identity.key").is_file() or (args.state / "history.sqlite").is_file():
            for name in ("receipt.json", "audit.json"):
                save_json(args.state / name, {"status": "unavailable"})
        study = prepare(args.data, args.state, shift=not args.no_shift)
        result = {
            "study": study.count(OFFICIAL),
            "checks": study.checks,
        }
        if args.demo:
            result["lab"] = demonstration(args.data)
        save_json(args.state / "receipt.json", result)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        if args.demo and not result["lab"]["verified"]:
            return 2
        if not args.no_serve:
            print(f"Second Query is ready at http://127.0.0.1:{args.port}", flush=True)
            uvicorn.run(
                create_app(study, args.data),
                host="127.0.0.1",
                port=args.port,
                access_log=False,
                log_level="critical",
                proxy_headers=False,
            )
        return 0
    except (OSError, ValueError, IntegrityError) as error:
        message = {
            "status": "unavailable",
            "check": (
                "Study integrity or release history"
                if isinstance(error, IntegrityError)
                else "Input layout, local state or filesystem"
            ),
        }
        print(json.dumps(message))
        return 2
    except Exception:
        print(json.dumps({"status": "unavailable", "check": "Study processing"}))
        return 2
    finally:
        if study is not None:
            study.close()


if __name__ == "__main__":
    raise SystemExit(main())
