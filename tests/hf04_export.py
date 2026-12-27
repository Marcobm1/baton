"""Export just the two approved pilot inputs from a Huo checkout."""

import json
from pathlib import Path
import sys

from baton.i18n import STRINGS


def pilot_strings():
    return {
        language: {key.removeprefix("pilot_"): text for key, text in table.items() if key.startswith("pilot_")}
        for language, table in STRINGS.items()
    }


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve(strict=True)
    if json.loads((target / "package.json").read_text(encoding="utf-8"))["name"] != "huo-read-only":
        raise SystemExit("Expected the read-only pilot directory.")
    (target / "src/catalogue.json").write_text(
        json.dumps(pilot_strings(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
    )
    icon = Path(__file__).resolve().parents[1] / "baton/static/huo-icon.svg"
    (target / "src/huo.svg").write_text(icon.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
