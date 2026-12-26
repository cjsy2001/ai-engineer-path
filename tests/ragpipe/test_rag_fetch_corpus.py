"""FR-001, research.md R-01: the corpus is picked by a rule in a script. A fake `get`."""

import json
from pathlib import Path

import pytest

from exercises.rag_fetch_corpus import (
    API,
    RAW,
    FetchError,
    FetchRefused,
    fetch,
    main,
    raw_url,
    select,
)

ECOSYSTEMS = ("pip", "npm")
OLD = "GHSA-aaaa-aaaa-aaaa"  # a record of spec 001, on disk
KNOWN = "GHSA-kkkk-kkkk-kkkk"  # a widely known advisory, in no listing


def ghsa(prefix: str, number: int) -> str:
    """`ghsa("p", 3)` -> `GHSA-p000-0000-0003`."""
    return f"GHSA-{prefix}000-0000-{number:04d}"


def entry(ghsa_id: str, day: int, **fields) -> dict:
    """One advisory as `GET /advisories` lists it. A higher `day` is newer."""
    return {
        "ghsa_id": ghsa_id,
        "published_at": f"2026-11-{day:02d}T10:00:00Z",
        "withdrawn_at": None,
        "type": "reviewed",
        **fields,
    }


def listing(prefix: str, count: int) -> list[dict]:
    """`count` advisories, newest first: number 1 is the newest."""
    return [entry(ghsa(prefix, n), 29 - n) for n in range(1, count + 1)]


def osv(ghsa_id: str) -> bytes:
    return json.dumps({"id": ghsa_id, "summary": "s", "details": "d"}).encode()


class FakeGet:
    """Answers the three kinds of request from memory and keeps every URL it was asked for."""

    def __init__(self, listings: dict[str, list[dict]], known: dict[str, dict] | None = None):
        self.listings = listings
        self.known = known or {}
        self.records: dict[str, bytes] = {}
        self.refuse: dict[str, int] = {}
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        for marker, status in self.refuse.items():
            if marker in url:
                raise FetchRefused(status, url)
        if url.startswith(f"{API}?"):
            ecosystem = url.split("ecosystem=")[1].split("&")[0]
            return json.dumps(self.listings[ecosystem]).encode()
        if url.startswith(f"{API}/"):
            return json.dumps(self.known[url.rsplit("/", 1)[1]]).encode()
        assert url.startswith(f"{RAW}/"), url
        ghsa_id = url.rsplit("/", 1)[1].removesuffix(".json")
        return self.records.get(ghsa_id, osv(ghsa_id))


@pytest.fixture
def spec001_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "advisories" / "osv"
    folder.mkdir(parents=True)
    (folder / f"{OLD}.json").write_bytes(b'{"id": "GHSA-aaaa-aaaa-aaaa",   "kept": "as it is"}\n')
    return folder


def run(get: FakeGet, tmp_path: Path, spec001_dir: Path, **options):
    defaults = {
        "known_ids": (KNOWN,),
        "ecosystems": ECOSYSTEMS,
        "per_ecosystem": 3,
        "minimum": 8,
        "fetched_on": "2026-12-26",
    }
    return fetch(get, spec001_dir=spec001_dir, out_dir=tmp_path / "corpus", **(defaults | options))


def known_reply(day: str = "2018-11-26T23:58:21Z", **fields) -> dict:
    return {
        KNOWN: {"ghsa_id": KNOWN, "published_at": day, "type": "reviewed", "withdrawn_at": None}
        | fields
    }


# --- select: the rule ---


def test_the_rule_takes_the_fixed_ids_and_the_newest_of_each_ecosystem():
    listings = {"pip": listing("p", 5), "npm": listing("n", 5)}

    selection = select(listings, [OLD], [KNOWN], per_ecosystem=3, minimum=8)

    assert selection.spec001 == (OLD,)
    assert selection.known == (KNOWN,)
    assert selection.by_ecosystem == {
        "pip": (ghsa("p", 1), ghsa("p", 2), ghsa("p", 3)),
        "npm": (ghsa("n", 1), ghsa("n", 2), ghsa("n", 3)),
    }
    assert selection.per_ecosystem == 3
    assert len(selection.ids) == 8
    assert selection.left_out == ()


def test_the_newest_are_taken_by_date_whatever_the_order_of_the_listing():
    shuffled = [entry(ghsa("p", 1), 5), entry(ghsa("p", 2), 20), entry(ghsa("p", 3), 9)]

    selection = select({"pip": shuffled}, [], [], per_ecosystem=2, minimum=2)

    assert selection.by_ecosystem["pip"] == (ghsa("p", 2), ghsa("p", 3))


def test_the_top_up_raises_every_ecosystem_by_the_same_number_until_the_minimum():
    listings = {"pip": listing("p", 6), "npm": listing("n", 6)}

    selection = select(listings, [OLD], [KNOWN], per_ecosystem=3, minimum=11)

    assert selection.per_ecosystem == 5
    assert len(selection.by_ecosystem["pip"]) == len(selection.by_ecosystem["npm"]) == 5
    assert len(selection.ids) == 12


def test_listings_that_run_out_under_the_minimum_are_an_error():
    listings = {"pip": listing("p", 4), "npm": listing("n", 4)}

    with pytest.raises(FetchError, match="ran out at 10 advisories; the rule needs 11"):
        select(listings, [OLD], [KNOWN], per_ecosystem=3, minimum=11)


def test_repeats_are_removed_and_counted_once():
    shared = ghsa("p", 2)
    listings = {
        "pip": [entry(ghsa("p", 1), 28), entry(shared, 27), entry(OLD, 26)],
        "npm": [entry(shared, 27), entry(ghsa("n", 1), 25), entry(KNOWN, 24)],
    }

    selection = select(listings, [OLD], [KNOWN, OLD], per_ecosystem=3, minimum=5)

    assert selection.known == (KNOWN,)
    assert selection.by_ecosystem == {"pip": (ghsa("p", 1), shared), "npm": (ghsa("n", 1),)}
    assert sorted(selection.ids) == sorted(set(selection.ids))
    assert len(selection.ids) == 5


def test_a_withdrawn_or_unreviewed_advisory_is_passed_over():
    listings = {
        "pip": [
            entry(ghsa("p", 1), 28, withdrawn_at="2026-12-01T00:00:00Z"),
            entry(ghsa("p", 2), 27, type="unreviewed"),
            entry(ghsa("p", 3), 26),
            entry(ghsa("p", 4), 25),
        ]
    }

    selection = select(listings, [], [], per_ecosystem=2, minimum=2)

    assert selection.by_ecosystem["pip"] == (ghsa("p", 3), ghsa("p", 4))


def test_an_excluded_id_is_not_selected_is_listed_and_the_top_up_replaces_it():
    listings = {"pip": listing("p", 5), "npm": listing("n", 5)}
    flagged = ghsa("p", 2)

    selection = select(listings, [OLD], [KNOWN], per_ecosystem=3, minimum=8, exclude_ids=[flagged])

    assert flagged not in selection.ids
    assert selection.left_out == (flagged,)
    assert selection.per_ecosystem == 4
    assert selection.by_ecosystem["pip"] == (ghsa("p", 1), ghsa("p", 3), ghsa("p", 4))
    assert len(selection.ids) >= 8


def test_excluding_never_removes_a_fixed_record():
    listings = {"pip": listing("p", 3)}

    selection = select(
        listings, [OLD], [KNOWN], per_ecosystem=3, minimum=5, exclude_ids=[OLD, KNOWN]
    )

    assert selection.spec001 == (OLD,)
    assert selection.known == (KNOWN,)
    assert selection.left_out == ()


def test_an_entry_with_a_bad_id_or_date_is_reported_and_not_selected():
    listings = {
        "pip": [
            entry("GHSA-xxxx/../../etc", 28),
            entry(ghsa("p", 2), 27, published_at="../../2026-11"),
            entry(ghsa("p", 3), 26, published_at=None),
            entry(ghsa("p", 4), 25),
        ]
    }

    selection = select(listings, [], [], per_ecosystem=4, minimum=1)

    assert selection.by_ecosystem["pip"] == (ghsa("p", 4),)
    assert selection.not_usable == (
        ("(an id that is not a GHSA id)", "bad_id"),
        (ghsa("p", 2), "bad_published_at"),
        (ghsa("p", 3), "bad_published_at"),
    )


# --- raw_url: what may reach a URL ---


def test_the_raw_url_holds_year_month_and_id():
    url = raw_url("GHSA-jfh8-c2jp-5v3q", "2021-12-10T00:40:56Z")

    assert url == f"{RAW}/2021/12/GHSA-jfh8-c2jp-5v3q/GHSA-jfh8-c2jp-5v3q.json"


@pytest.mark.parametrize(
    "ghsa_id",
    [
        "GHSA-jfh8-c2jp-5v3q/..",
        "../GHSA-jfh8-c2jp-5v3q",
        "GHSA-JFH8-C2JP-5V3Q",
        "CVE-2021-44228",
        "",
    ],
)
def test_an_id_outside_the_pattern_is_refused_and_not_echoed(ghsa_id: str):
    with pytest.raises(FetchError) as caught:
        raw_url(ghsa_id, "2021-12-10T00:40:56Z")

    assert ".." not in str(caught.value)


@pytest.mark.parametrize("published_at", ["../../x", "21-12-10", "2021/12/10", "", None, 20211210])
def test_a_date_without_year_and_month_is_refused(published_at):
    with pytest.raises(FetchError, match="published_at does not start with a year and a month"):
        raw_url("GHSA-jfh8-c2jp-5v3q", published_at)


# --- fetch: requests and files ---


def test_fetch_writes_each_record_and_the_selection(tmp_path: Path, spec001_dir: Path):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())

    selection = run(get, tmp_path, spec001_dir)

    osv_dir = tmp_path / "corpus" / "osv"
    assert sorted(p.stem for p in osv_dir.glob("*.json")) == sorted(selection.ids)
    assert len(selection.ids) == 8
    # A record of spec 001 is copied byte for byte and never requested.
    assert (osv_dir / f"{OLD}.json").read_bytes() == (spec001_dir / f"{OLD}.json").read_bytes()
    assert not any(OLD in url for url in get.urls)
    # A fetched record is written as received.
    assert (osv_dir / f"{ghsa('p', 1)}.json").read_bytes() == osv(ghsa("p", 1))

    text = (tmp_path / "corpus" / "SELECTION.md").read_text(encoding="utf-8")
    assert "Date fetched: 2026-12-26." in text
    assert "## Rule" in text
    assert "## Spec 001 (1)" in text and f"- {OLD}" in text
    assert "## Widely known (1)" in text and f"- {KNOWN}" in text
    assert "## Newest: pip (3)" in text and "## Newest: npm (3)" in text
    assert "## Left out (0)" in text
    assert "Total: 8 records." in text


def test_fetch_makes_one_list_request_per_ecosystem_one_lookup_and_one_raw_request_per_record(
    tmp_path: Path, spec001_dir: Path
):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())

    run(get, tmp_path, spec001_dir)

    lists = [url for url in get.urls if url.startswith(f"{API}?")]
    lookups = [url for url in get.urls if url.startswith(f"{API}/")]
    raws = [url for url in get.urls if url.startswith(RAW)]
    assert len(lists) == 2 and len(lookups) == 1 and len(raws) == 7
    assert all(
        "type=reviewed" in u and "sort=published" in u and "per_page=100" in u for u in lists
    )
    assert lookups == [f"{API}/{KNOWN}"]


def test_a_widely_known_id_is_looked_up_for_its_date(tmp_path: Path, spec001_dir: Path):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())

    run(get, tmp_path, spec001_dir)

    assert f"{RAW}/2018/11/{KNOWN}/{KNOWN}.json" in get.urls
    assert f"{RAW}/2026/11/{ghsa('p', 1)}/{ghsa('p', 1)}.json" in get.urls


def test_a_withdrawn_widely_known_advisory_stops_the_fetch(tmp_path: Path, spec001_dir: Path):
    reply = known_reply(withdrawn_at="2026-01-01T00:00:00Z")
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, reply)

    with pytest.raises(FetchError, match="withdrawn or not reviewed"):
        run(get, tmp_path, spec001_dir)

    assert not (tmp_path / "corpus").exists()


def test_an_excluded_id_is_never_requested_and_is_listed_with_its_reason(
    tmp_path: Path, spec001_dir: Path
):
    flagged = ghsa("p", 2)
    get = FakeGet({"pip": listing("p", 5), "npm": listing("n", 5)}, known_reply())

    selection = run(get, tmp_path, spec001_dir, exclude={flagged: "generic-api-key"})

    assert flagged not in selection.ids
    assert not any(flagged in url for url in get.urls)
    assert not (tmp_path / "corpus" / "osv" / f"{flagged}.json").exists()
    assert ghsa("p", 4) in selection.ids  # the top-up took the next one
    text = (tmp_path / "corpus" / "SELECTION.md").read_text(encoding="utf-8")
    assert "## Left out (1)" in text
    assert f"- {flagged}: generic-api-key" in text


def test_a_second_run_removes_the_files_of_the_first(tmp_path: Path, spec001_dir: Path):
    flagged = ghsa("p", 2)
    get = FakeGet({"pip": listing("p", 5), "npm": listing("n", 5)}, known_reply())
    run(get, tmp_path, spec001_dir)
    assert (tmp_path / "corpus" / "osv" / f"{flagged}.json").exists()

    selection = run(get, tmp_path, spec001_dir, exclude={flagged: "x"})

    osv_dir = tmp_path / "corpus" / "osv"
    assert sorted(p.stem for p in osv_dir.glob("*.json")) == sorted(selection.ids)


@pytest.mark.parametrize("marker", ["ecosystem=npm", f"/{KNOWN}", ghsa("n", 3)])
def test_a_refused_request_stops_with_the_status_and_writes_nothing(
    tmp_path: Path, spec001_dir: Path, marker: str
):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())
    get.refuse = {marker: 403}

    with pytest.raises(FetchRefused) as caught:
        run(get, tmp_path, spec001_dir)

    assert caught.value.status == 403
    assert "HTTP 403" in str(caught.value)
    assert not (tmp_path / "corpus").exists()


def test_a_bad_id_or_date_in_a_listing_never_reaches_a_url_or_a_path(
    tmp_path: Path, spec001_dir: Path
):
    bad_date = ghsa("p", 9)
    pip = [
        entry("GHSA-evil/../../../outside", 28),
        entry(bad_date, 27, published_at="../../../etc/passwd"),
        *listing("p", 4),
    ]
    get = FakeGet({"pip": pip, "npm": listing("n", 4)}, known_reply())

    selection = run(get, tmp_path, spec001_dir)

    assert not any(".." in url or "evil" in url or "passwd" in url for url in get.urls)
    assert not any(bad_date in url for url in get.urls)
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert written == sorted(
        [f"advisories/osv/{OLD}.json", "corpus/SELECTION.md"]
        + [f"corpus/osv/{ghsa_id}.json" for ghsa_id in selection.ids]
    )
    text = (tmp_path / "corpus" / "SELECTION.md").read_text(encoding="utf-8")
    assert "## Not usable (2)" in text
    assert f"- {bad_date}: bad_published_at" in text
    assert "evil" not in text


def test_a_bad_date_from_a_lookup_stops_the_fetch(tmp_path: Path, spec001_dir: Path):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply("../../2018-11"))

    with pytest.raises(FetchError, match="published_at does not start with a year and a month"):
        run(get, tmp_path, spec001_dir)

    assert not any(".." in url for url in get.urls)


def test_a_record_that_holds_another_id_is_refused(tmp_path: Path, spec001_dir: Path):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())
    get.records[ghsa("n", 1)] = osv(ghsa("n", 2))

    with pytest.raises(FetchError, match="holds another id"):
        run(get, tmp_path, spec001_dir)

    assert not (tmp_path / "corpus").exists()


def test_a_reply_that_is_not_json_is_refused(tmp_path: Path, spec001_dir: Path):
    get = FakeGet({"pip": listing("p", 4), "npm": listing("n", 4)}, known_reply())
    get.records[ghsa("n", 1)] = b"<html>rate limited</html>"

    with pytest.raises(FetchError, match="the reply is not JSON"):
        run(get, tmp_path, spec001_dir)


# --- the command line ---


def test_main_prints_the_counts_and_exits_0(tmp_path: Path, spec001_dir: Path, capsys):
    get = FakeGet(
        {e: listing(e[0], 80) for e in ("pip", "npm", "maven", "go")},
        {i: known_reply()[KNOWN] | {"ghsa_id": i} for i in _known_ids()},
    )

    code = main([], get=get, spec001_dir=spec001_dir, out_dir=tmp_path / "corpus")

    out = capsys.readouterr().out
    assert code == 0
    assert "spec 001: 1" in out and "widely known: 12" in out
    assert "newest pip: 75 (of the newest 75)" in out
    assert "total: 313 records" in out
    assert len(list((tmp_path / "corpus" / "osv").glob("*.json"))) == 313


def test_main_takes_exclude_with_a_reason(tmp_path: Path, spec001_dir: Path, capsys):
    flagged = ghsa("p", 2)
    get = FakeGet(
        {e: listing(e[0], 80) for e in ("pip", "npm", "maven", "go")},
        {i: known_reply()[KNOWN] | {"ghsa_id": i} for i in _known_ids()},
    )

    code = main(
        ["--exclude", f"{flagged}:aws-access-token"],
        get=get,
        spec001_dir=spec001_dir,
        out_dir=tmp_path / "corpus",
    )

    assert code == 0
    assert "left out: 1" in capsys.readouterr().out
    text = (tmp_path / "corpus" / "SELECTION.md").read_text(encoding="utf-8")
    assert f"- {flagged}: aws-access-token" in text


def test_main_reports_a_refusal_on_one_line_and_exits_2(tmp_path: Path, spec001_dir: Path, capsys):
    get = FakeGet({e: listing(e[0], 80) for e in ("pip", "npm", "maven", "go")})
    get.refuse = {"ecosystem=maven": 429}

    code = main([], get=get, spec001_dir=spec001_dir, out_dir=tmp_path / "corpus")

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.startswith("rag_fetch_corpus: HTTP 429 for ")
    assert captured.err.count("\n") == 1


def test_main_refuses_an_exclude_that_is_not_an_id(tmp_path: Path, spec001_dir: Path, capsys):
    get = FakeGet({})

    code = main(["--exclude", "../x"], get=get, spec001_dir=spec001_dir, out_dir=tmp_path / "c")

    assert code == 2
    assert get.urls == []
    assert ".." not in capsys.readouterr().err


def _known_ids() -> tuple[str, ...]:
    from exercises.rag_fetch_corpus import KNOWN_IDS

    return KNOWN_IDS


def test_the_script_names_the_twelve_widely_known_advisories():
    ids = _known_ids()

    assert len(ids) == len(set(ids)) == 12
    assert "GHSA-jfh8-c2jp-5v3q" in ids and "GHSA-mh6f-8j2x-4483" in ids
