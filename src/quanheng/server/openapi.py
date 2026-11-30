"""Print the interface description; the front end generates its TypeScript types from it.

uv run python -m quanheng.server.openapi > web/src/api/openapi.json
"""

import json
import sys
from pathlib import Path
from typing import Any

from quanheng.server.app import Settings, create_app


def schema() -> dict[str, Any]:
    app = create_app(
        Settings(data_dir=Path("."), token="", allowed_origins=frozenset(), static_dir=Path("."))
    )
    data: dict[str, Any] = app.openapi()
    return data


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    print(json.dumps(schema(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
