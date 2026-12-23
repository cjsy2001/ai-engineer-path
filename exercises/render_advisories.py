"""Render each OSV record in data/advisories/osv/ as a text file (research.md R-10).

Uses no model and no network: the same records always give the same text.
"""

import json
from pathlib import Path

ADVISORIES = Path(__file__).resolve().parents[1] / "data" / "advisories"


def version_ranges(events: list[dict[str, str]]) -> list[str]:
    """Turn the ordered events of one OSV range into readable version ranges."""
    ranges: list[str] = []
    start: str | None = None
    for event in events:
        if "introduced" in event:
            start = event["introduced"]
            continue
        for key, operator in (("fixed", "<"), ("last_affected", "<=")):
            if key in event:
                lower = f">= {start}, " if start not in (None, "0") else ""
                ranges.append(f"{lower}{operator} {event[key]}")
                start = None
    if start is not None:
        ranges.append("all versions" if start == "0" else f">= {start}")
    return ranges


def render(record: dict) -> str:
    """Render one record; a line is present only when the record holds its value."""
    affected = record.get("affected", [])
    events = [r.get("events", []) for a in affected for r in a.get("ranges", [])]
    packages = [
        f"{a['package']['name']} ({a['package']['ecosystem']})" for a in affected if "package" in a
    ]
    fields = {
        "Severity": [record.get("database_specific", {}).get("severity", "").lower()],
        "Package": list(dict.fromkeys(packages)),
        "Affected versions": [text for group in events for text in version_ranges(group)],
        "First patched version": list(
            dict.fromkeys(e["fixed"] for group in events for e in group if "fixed" in e)
        ),
        "CVE ids": [alias for alias in record.get("aliases", []) if alias.startswith("CVE-")],
    }
    lines = [f"{name}: {'; '.join(values)}" for name, values in fields.items() if any(values)]
    details = record.get("details", "").replace("\r\n", "\n").strip()
    blocks = [record.get("summary", "").strip(), "\n".join(lines), details]
    return "\n\n".join(block for block in blocks if block) + "\n"


def main() -> None:
    paths = sorted((ADVISORIES / "osv").glob("*.json"))
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        target = ADVISORIES / f"{path.stem}.txt"
        target.write_text(render(record), encoding="utf-8", newline="\n")
    print(f"rendered {len(paths)} advisories")


if __name__ == "__main__":
    main()
