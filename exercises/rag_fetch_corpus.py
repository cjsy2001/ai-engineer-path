"""Fetch the corpus of spec 003 from the GitHub Advisory Database (research.md R-01).

Run once by hand: `uv run python -m exercises.rag_fetch_corpus [--exclude GHSA-...[:reason]]`.
It uses the network and no token, and it is the only code of spec 003 that does, besides the
model call. The selection rule is fixed here, before any retrieval score exists:

1. the records of spec 001, copied unchanged from data/advisories/osv/;
2. the widely known advisories named in KNOWN_IDS;
3. for each ecosystem of ECOSYSTEMS, the newest reviewed advisories that are not withdrawn.

A fetched record is written as received; no record is edited.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC001_DIR = ROOT / "data" / "advisories" / "osv"
OUT_DIR = ROOT / "data" / "corpus"

API = "https://api.github.com/advisories"
RAW = "https://raw.githubusercontent.com/github/advisory-database/main/advisories/github-reviewed"
ECOSYSTEMS = ("pip", "npm", "maven", "go")
PER_ECOSYSTEM = 75
MINIMUM = 300
LIST_PAGE = 100
TIMEOUT_SECONDS = 30

# Widely known advisories (research.md R-01), picked by name for the memory-tempting questions.
KNOWN_IDS = (
    "GHSA-jfh8-c2jp-5v3q",  # CVE-2021-44228, Log4j
    "GHSA-7rjr-3q55-vv33",  # CVE-2021-45046, Log4j, incomplete fix
    "GHSA-36p3-wjmg-h94x",  # CVE-2022-22965, Spring Framework
    "GHSA-599f-7c49-w659",  # CVE-2022-42889, Apache Commons Text
    "GHSA-j77q-2qqg-6989",  # CVE-2017-5638, Apache Struts
    "GHSA-qxxx-2pp7-5hmx",  # CVE-2017-7525, jackson-databind
    "GHSA-8q59-q68h-6hv4",  # CVE-2020-14343, PyYAML
    "GHSA-jf85-cpcp-j695",  # CVE-2019-10744, lodash
    "GHSA-xvch-5gv4-984h",  # CVE-2021-44906, minimist
    "GHSA-qppj-fm5r-hxr3",  # CVE-2023-44487, HTTP/2 stream cancellation
    "GHSA-6c3j-c64m-qhgq",  # CVE-2019-11358, jQuery
    "GHSA-mh6f-8j2x-4483",  # event-stream and flatmap-stream
)

GHSA_ID = re.compile(r"GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}")
YEAR_MONTH = re.compile(r"(\d{4})-(\d{2})-")

Get = Callable[[str], bytes]


class FetchError(Exception):
    """The corpus cannot be fetched or selected as the rule asks."""


class FetchRefused(FetchError):
    """A request was refused; the run stops with the HTTP status."""

    def __init__(self, status: int | None, url: str) -> None:
        self.status = status
        self.url = url
        shown = "no response" if status is None else f"HTTP {status}"
        super().__init__(f"{shown} for {url}")


@dataclass(frozen=True)
class Selection:
    """The ids of the corpus by group, and what was left out and why."""

    spec001: tuple[str, ...]
    known: tuple[str, ...]
    by_ecosystem: dict[str, tuple[str, ...]]
    left_out: tuple[str, ...]
    not_usable: tuple[tuple[str, str], ...]
    per_ecosystem: int

    @property
    def ids(self) -> tuple[str, ...]:
        """Every id once, in group order."""
        newest = [i for group in self.by_ecosystem.values() for i in group]
        return (*self.spec001, *self.known, *newest)


def is_ghsa_id(value: object) -> bool:
    return isinstance(value, str) and GHSA_ID.fullmatch(value) is not None


def year_month(published_at: object) -> tuple[str, str] | None:
    """The year and month a raw path needs, or None when the value does not start with them."""
    if not isinstance(published_at, str):
        return None
    match = YEAR_MONTH.match(published_at)
    return (match.group(1), match.group(2)) if match else None


def raw_url(ghsa_id: str, published_at: str) -> str:
    """The URL of one OSV record. Refuses an id or a date that does not match its pattern."""
    if not is_ghsa_id(ghsa_id):
        raise FetchError("an advisory id does not match the GHSA pattern; it is not fetched")
    parts = year_month(published_at)
    if parts is None:
        raise FetchError(f"{ghsa_id}: published_at does not start with a year and a month")
    year, month = parts
    return f"{RAW}/{year}/{month}/{ghsa_id}/{ghsa_id}.json"


def usable(listing: Iterable[Mapping]) -> tuple[list[Mapping], list[tuple[str, str]]]:
    """Split one listing into advisories the rule may take, newest first, and unusable ones.

    Withdrawn and unreviewed advisories are passed over without a report. An entry whose id or
    date cannot be used in a URL or a path is reported and never fetched.
    """
    taken: list[Mapping] = []
    reported: list[tuple[str, str]] = []
    for entry in listing:
        ghsa_id = entry.get("ghsa_id")
        if not is_ghsa_id(ghsa_id):
            reported.append(("(an id that is not a GHSA id)", "bad_id"))
            continue
        if entry.get("withdrawn_at") or entry.get("type", "reviewed") != "reviewed":
            continue
        if year_month(entry.get("published_at")) is None:
            reported.append((ghsa_id, "bad_published_at"))
            continue
        taken.append(entry)
    taken.sort(key=lambda e: e["ghsa_id"])
    taken.sort(key=lambda e: e["published_at"], reverse=True)
    return taken, reported


def select(
    listings: Mapping[str, Sequence[Mapping]],
    spec001_ids: Sequence[str],
    known_ids: Sequence[str],
    per_ecosystem: int = PER_ECOSYSTEM,
    minimum: int = MINIMUM,
    exclude_ids: Sequence[str] = (),
) -> Selection:
    """Apply the selection rule and return the ids by group.

    Each ecosystem gives its `per_ecosystem` newest usable advisories. An id of `exclude_ids` among
    them is not taken and is listed as left out. Repeats are removed. While the total is under
    `minimum`, every ecosystem gives one more; when no listing has one more to give, it is an error.
    """
    excluded = set(exclude_ids)
    fixed = list(dict.fromkeys([*spec001_ids, *(i for i in known_ids if i not in spec001_ids)]))
    spec001 = tuple(dict.fromkeys(spec001_ids))
    known = tuple(i for i in dict.fromkeys(known_ids) if i not in spec001)

    candidates: dict[str, list[str]] = {}
    not_usable: list[tuple[str, str]] = []
    for ecosystem, listing in listings.items():
        taken, reported = usable(listing)
        candidates[ecosystem] = [entry["ghsa_id"] for entry in taken]
        not_usable.extend(reported)

    count = per_ecosystem
    longest = max((len(ids) for ids in candidates.values()), default=0)
    while True:
        seen = set(fixed)
        by_ecosystem: dict[str, tuple[str, ...]] = {}
        left_out: list[str] = []
        for ecosystem, ids in candidates.items():
            group: list[str] = []
            for ghsa_id in ids[:count]:
                if ghsa_id in excluded:
                    if ghsa_id not in left_out and ghsa_id not in fixed:
                        left_out.append(ghsa_id)
                    continue
                if ghsa_id not in seen:
                    seen.add(ghsa_id)
                    group.append(ghsa_id)
            by_ecosystem[ecosystem] = tuple(group)
        if len(seen) >= minimum:
            return Selection(
                spec001, known, by_ecosystem, tuple(left_out), tuple(not_usable), count
            )
        if count >= longest:
            raise FetchError(
                f"the listings ran out at {len(seen)} advisories; the rule needs {minimum}"
            )
        count += 1


def http_get(url: str) -> bytes:
    """GET with the standard library and no token. A refusal raises FetchRefused."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "rag-fetch-corpus", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise FetchRefused(error.code, url) from None
    except (urllib.error.URLError, TimeoutError):
        raise FetchRefused(None, url) from None


def list_url(ecosystem: str) -> str:
    return (
        f"{API}?type=reviewed&ecosystem={ecosystem}"
        f"&sort=published&direction=desc&per_page={LIST_PAGE}"
    )


def parse_json(body: bytes, what: str) -> object:
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise FetchError(f"{what}: the reply is not JSON") from None


def spec001_records(spec001_dir: Path) -> dict[str, bytes]:
    """The records of spec 001 as they are on disk, by id."""
    records: dict[str, bytes] = {}
    for path in sorted(spec001_dir.glob("*.json")):
        if not is_ghsa_id(path.stem):
            raise FetchError("a file of spec 001 is not named by a GHSA id")
        records[path.stem] = path.read_bytes()
    return records


def selection_markdown(selection: Selection, fetched_on: str, reasons: Mapping[str, str]) -> str:
    """SELECTION.md: the rule, the date and the ids by group."""
    lines = [
        "# Corpus selection",
        "",
        "Written by `exercises/rag_fetch_corpus.py` (spec 003, research.md R-01).",
        "",
        f"Date fetched: {fetched_on}.",
        "",
        "## Rule",
        "",
        "Fixed before any retrieval score existed:",
        "",
        "1. the records of spec 001, copied unchanged from `data/advisories/osv/`;",
        "2. the widely known advisories named in the script;",
        f"3. for each of {', '.join(ECOSYSTEMS)}: the {selection.per_ecosystem} most recently"
        " published advisories that are GitHub-reviewed and not withdrawn at fetch time.",
        "",
        f"Repeats are removed. The rule asks for at least {MINIMUM} records; when the total is"
        " lower, step 3 takes one more per ecosystem, the same number for each, until it is met.",
        "A record that the secret scan flags is left out by id and is listed below; no record is",
        "edited.",
        "",
        f"Total: {len(selection.ids)} records.",
        "",
        f"## Spec 001 ({len(selection.spec001)})",
        "",
        *[f"- {ghsa_id}" for ghsa_id in selection.spec001],
        "",
        f"## Widely known ({len(selection.known)})",
        "",
        *[f"- {ghsa_id}" for ghsa_id in selection.known],
    ]
    for ecosystem, ids in selection.by_ecosystem.items():
        lines += ["", f"## Newest: {ecosystem} ({len(ids)})", ""]
        lines += [f"- {ghsa_id}" for ghsa_id in ids]
    lines += ["", f"## Left out ({len(selection.left_out)})", ""]
    lines += [f"- {i}: {reasons.get(i, 'excluded by --exclude')}" for i in selection.left_out]
    if not selection.left_out:
        lines.append("None.")
    lines += ["", f"## Not usable ({len(selection.not_usable)})", ""]
    lines += [f"- {ghsa_id}: {reason}" for ghsa_id, reason in selection.not_usable]
    if not selection.not_usable:
        lines.append("None.")
    return "\n".join(lines) + "\n"


def fetch(
    get: Get = http_get,
    *,
    spec001_dir: Path = SPEC001_DIR,
    out_dir: Path = OUT_DIR,
    exclude: Mapping[str, str] | None = None,
    known_ids: Sequence[str] = KNOWN_IDS,
    ecosystems: Sequence[str] = ECOSYSTEMS,
    per_ecosystem: int = PER_ECOSYSTEM,
    minimum: int = MINIMUM,
    fetched_on: str | None = None,
) -> Selection:
    """Fetch the corpus into `out_dir`. Nothing is written until every record has arrived.

    `exclude` maps an id to the reason it is left out. `get` is the HTTP function, so the tests
    pass a fake and use no network.
    """
    exclude = dict(exclude or {})
    for ghsa_id in (*exclude, *known_ids):
        if not is_ghsa_id(ghsa_id):
            raise FetchError("an id given to the fetch does not match the GHSA pattern")

    local = spec001_records(spec001_dir)

    listings: dict[str, list[Mapping]] = {}
    published: dict[str, str] = {}
    for ecosystem in ecosystems:
        listing = parse_json(get(list_url(ecosystem)), f"listing of {ecosystem}")
        if not isinstance(listing, list):
            raise FetchError(f"listing of {ecosystem}: the reply is not a list")
        listings[ecosystem] = [entry for entry in listing if isinstance(entry, dict)]

    selection = select(listings, list(local), known_ids, per_ecosystem, minimum, list(exclude))

    for listing in listings.values():
        for entry in usable(listing)[0]:
            published[entry["ghsa_id"]] = entry["published_at"]
    for ghsa_id in selection.known:
        advisory = parse_json(get(f"{API}/{ghsa_id}"), ghsa_id)
        if not isinstance(advisory, dict) or advisory.get("ghsa_id") != ghsa_id:
            raise FetchError(f"{ghsa_id}: the lookup returned another advisory")
        if advisory.get("withdrawn_at") or advisory.get("type") != "reviewed":
            raise FetchError(f"{ghsa_id}: a widely known advisory is withdrawn or not reviewed")
        published[ghsa_id] = advisory.get("published_at")

    records: dict[str, bytes] = dict(local)
    for ghsa_id in selection.ids:
        if ghsa_id in records:
            continue
        body = get(raw_url(ghsa_id, published[ghsa_id]))
        record = parse_json(body, ghsa_id)
        if not isinstance(record, dict) or record.get("id") != ghsa_id:
            raise FetchError(f"{ghsa_id}: the fetched record holds another id")
        records[ghsa_id] = body

    osv_dir = out_dir / "osv"
    osv_dir.mkdir(parents=True, exist_ok=True)
    for stale in osv_dir.glob("*.json"):
        stale.unlink()
    for ghsa_id in selection.ids:
        (osv_dir / f"{ghsa_id}.json").write_bytes(records[ghsa_id])
    day = fetched_on or datetime.now(UTC).date().isoformat()
    (out_dir / "SELECTION.md").write_text(
        selection_markdown(selection, day, exclude), encoding="utf-8"
    )
    return selection


def parse_exclude(values: Sequence[str]) -> dict[str, str]:
    """`GHSA-xxxx-xxxx-xxxx` or `GHSA-xxxx-xxxx-xxxx:reason` -> id and reason."""
    exclude: dict[str, str] = {}
    for value in values:
        ghsa_id, _, reason = value.partition(":")
        if not is_ghsa_id(ghsa_id):
            raise FetchError("--exclude takes a GHSA id, optionally followed by `:reason`")
        exclude[ghsa_id] = reason.strip() or "excluded by --exclude"
    return exclude


def main(argv: Sequence[str] | None = None, *, get: Get = http_get, **paths: Path) -> int:
    parser = argparse.ArgumentParser(prog="rag_fetch_corpus", description=__doc__.splitlines()[0])
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="ID[:REASON]",
        help="leave this advisory out of the newest-per-ecosystem group (repeatable)",
    )
    args = parser.parse_args(argv)
    try:
        selection = fetch(get, exclude=parse_exclude(args.exclude), **paths)
    except FetchError as error:
        print(f"rag_fetch_corpus: {error}", file=sys.stderr)
        return 2
    print(f"spec 001: {len(selection.spec001)}")
    print(f"widely known: {len(selection.known)}")
    for ecosystem, ids in selection.by_ecosystem.items():
        print(f"newest {ecosystem}: {len(ids)} (of the newest {selection.per_ecosystem})")
    print(f"left out: {len(selection.left_out)}; not usable: {len(selection.not_usable)}")
    print(f"total: {len(selection.ids)} records")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
