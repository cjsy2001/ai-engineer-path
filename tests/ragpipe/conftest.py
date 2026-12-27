"""Shared fixtures of the pipeline tests: a small corpus under tmp_path, the fakes and settings.

No test reads the real corpus through these, and none reads `.rag/`. A later task may add a
fixture here; it does not change an existing one, because earlier tests rest on these records.
"""

import json
import os
from pathlib import Path

import pytest

from ragpipe.config import RagSettings
from ragpipe.embed import FakeEmbedder

FENCE = "```"

# One record with three markdown headings and a fenced block that holds a `#` line.
ALPHA_DETAILS = f"""alpha-yaml parses untrusted documents with a loader that can build any object.

### Impact
An attacker who controls a document passed to `load_all` can run arbitrary code in the process
that parses it. Applications that only call `safe_load` are not affected.

{FENCE}python
# not a heading: a comment
import alpha_yaml
alpha_yaml.load_all(untrusted)
{FENCE}

### Patches
The unsafe constructor was removed from the default loader in version 2.4.1.

### Workarounds
Call `safe_load` in place of `load_all`, or reject documents that hold a `!!python` tag."""

# One record with no heading and details over 2,000 characters.
BETA_PARAGRAPHS = (
    "beta-http reuses a pooled connection after a response whose body was cut short by the "
    "server. The next request on that connection can then read the rest of the earlier "
    "response as its own. In a client shared by several tenants this leaks one tenant's "
    "response body to another tenant.",
    "The flaw is in the connection pool, not in the parser. When the declared content length "
    "is larger than the bytes received before the read timeout, the pool marks the connection "
    "as idle and not as broken. Chunked responses that end without the final empty chunk are "
    "handled the same wrong way.",
    "Exploitation needs a server, or a proxy in front of it, that the attacker can make stall "
    "in the middle of a body. The attacker does not need credentials on the client. A stalled "
    "upstream behind a caching proxy is enough, which makes the precondition common in "
    "service meshes.",
    "Version 1.9.0 closes a connection whenever a body ends before its declared length, and "
    "adds a counter named `pool_discarded_total` so that operators can see how often this "
    "happens. The fix was backported to the 1.8 line as 1.8.7. Releases before 1.6.0 do not "
    "pool connections and are not affected.",
    "If an upgrade is not possible, set `pool_maxsize` to zero to switch pooling off, at the "
    "cost of one handshake per request. Setting a shorter read timeout does not help: it "
    "makes the short read more likely. Disabling keep-alive on the server side also removes "
    "the precondition.",
    "The issue was found during a load test in which response bodies of two accounts were "
    "swapped under packet loss. It was reported privately and fixed within nine days. There "
    "is no sign that it was used against a production system before the fix was released.",
    "Users of the asynchronous client are affected in the same way, because both clients "
    "share the pool. The streaming interface is affected only when the caller stops reading "
    "before the end of the body and then returns the response to the pool by hand.",
    "Reviewers should check any wrapper that catches the read timeout and retries on the same "
    "session, since that pattern hides the short read from the application and keeps the "
    "poisoned connection in use for the retry.",
)
BETA_DETAILS = "\n\n".join(BETA_PARAGRAPHS)

GAMMA_DETAILS = """## Summary
gamma-merge copies keys named `__proto__` and `constructor` from the source object.

## Details
A request body merged into a settings object can add properties to every object in the
process. Depending on the application this leads to denial of service or to a bypass of an
authorisation check that reads a property with a default. Fixed in 4.17.21 by skipping
the two keys."""

DELTA_DETAILS = (
    "delta-template compiles a template name taken from the query string without checking "
    "it against the template directory. A name that holds `../` reads any file the process "
    "can read and renders it into the response. Version 3.0.2 resolves the name and refuses "
    "one outside the directory."
)

EPSILON_DETAILS = """epsilon-core signs session cookies with a key derived from the start time.

### Impact
The key has 32 bits of entropy, so a cookie can be forged after about four billion guesses
made offline against one captured cookie. epsilon-cli ships the same module.

### Patches
Both packages draw the key from the operating system's random source since 0.9.3."""

ZETA_DETAILS = (
    "zeta-proxy forwards the `Host` header of the client to the upstream without checking it "
    "against the configured allow list. A request with a crafted header reaches internal "
    "services that trust the proxy's address. No patched version is available; restrict the "
    "upstream by network policy."
)


def _osv_record(ghsa_id: str, summary: str, details: str, **fields) -> dict:
    """One record in the shape of a file in data/corpus/osv/. `fields` replace top-level keys."""
    record = {
        "schema_version": "1.4.0",
        "id": ghsa_id,
        "modified": "2026-12-20T10:00:00Z",
        "published": "2026-12-01T09:30:00Z",
        "aliases": [],
        "summary": summary,
        "details": details,
        "severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:L/A:N"}],
        "affected": [
            {
                "package": {"ecosystem": "PyPI", "name": "sample-package"},
                "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}],
            }
        ],
        "references": [{"type": "WEB", "url": f"https://github.com/advisories/{ghsa_id}"}],
        "database_specific": {
            "cwe_ids": [],
            "severity": "MODERATE",
            "github_reviewed": True,
            "github_reviewed_at": "2026-12-01T09:30:00Z",
            "nvd_published_at": None,
        },
    }
    record.update(fields)
    return record


def _affected(ecosystem: str, name: str, *events: dict) -> dict:
    return {
        "package": {"ecosystem": ecosystem, "name": name},
        "ranges": [{"type": "ECOSYSTEM", "events": list(events)}],
    }


def _database(severity: str, *cwe_ids: str) -> dict:
    return {
        "cwe_ids": list(cwe_ids),
        "severity": severity,
        "github_reviewed": True,
        "github_reviewed_at": "2026-12-01T09:30:00Z",
        "nvd_published_at": None,
    }


def _fixture_records() -> list[dict]:
    return [
        _osv_record(
            "GHSA-aaaa-1111-0001",
            "Arbitrary code execution in alpha-yaml through load_all",
            ALPHA_DETAILS,
            aliases=["CVE-2099-0001"],
            published="2026-12-01T09:30:00Z",
            affected=[_affected("PyPI", "alpha-yaml", {"introduced": "0"}, {"fixed": "2.4.1"})],
            database_specific=_database("HIGH", "CWE-502"),
        ),
        _osv_record(
            "GHSA-bbbb-2222-0002",
            "beta-http leaks a response body across pooled connections",
            BETA_DETAILS,
            aliases=["CVE-2099-0002"],
            published="2026-12-02T09:30:00Z",
            affected=[
                _affected("PyPI", "beta-http", {"introduced": "1.6.0"}, {"fixed": "1.8.7"}),
                _affected("PyPI", "beta-http", {"introduced": "1.9.0rc1"}, {"fixed": "1.9.0"}),
            ],
            database_specific=_database("MODERATE", "CWE-200"),
        ),
        _osv_record(
            "GHSA-cccc-3333-0003",
            "Prototype pollution in gamma-merge",
            GAMMA_DETAILS,
            aliases=["CVE-2099-0003"],
            published="2026-12-03T09:30:00Z",
            affected=[_affected("npm", "gamma-merge", {"introduced": "0"}, {"fixed": "4.17.21"})],
            database_specific=_database("CRITICAL", "CWE-1321"),
        ),
        _osv_record(
            "GHSA-dddd-4444-0004",
            "Path traversal in delta-template",
            DELTA_DETAILS,
            aliases=["CVE-2099-0004"],
            published="2026-12-04T09:30:00Z",
            affected=[_affected("npm", "delta-template", {"introduced": "0"}, {"fixed": "3.0.2"})],
            database_specific=_database("HIGH", "CWE-22"),
        ),
        _osv_record(
            "GHSA-eeee-5555-0005",
            "Predictable session signing key in epsilon-core",
            EPSILON_DETAILS,
            aliases=["CVE-2099-0005", "CVE-2099-0055"],
            published="2026-12-05T09:30:00Z",
            affected=[
                _affected("PyPI", "epsilon-core", {"introduced": "0"}, {"fixed": "0.9.3"}),
                _affected("PyPI", "epsilon-cli", {"introduced": "0"}, {"fixed": "0.9.3"}),
            ],
            database_specific=_database("MODERATE", "CWE-330"),
        ),
        _osv_record(
            "GHSA-ffff-6666-0006",
            "Host header forwarding in zeta-proxy reaches internal services",
            ZETA_DETAILS,
            published="2026-12-06T09:30:00Z",
            affected=[
                _affected("npm", "zeta-proxy", {"introduced": "0"}, {"last_affected": "2.2.0"})
            ],
            database_specific=_database("CRITICAL", "CWE-918"),
        ),
    ]


@pytest.fixture
def osv_record():
    """`osv_record(id, summary, details, **fields)`: one record as a dict."""
    return _osv_record


@pytest.fixture
def fixture_ids() -> list[str]:
    """The ids of the six records of `corpus_dir`, in order."""
    return [record["id"] for record in _fixture_records()]


@pytest.fixture
def corpus_dir(tmp_path: Path) -> Path:
    """A corpus root under tmp_path with six records: two ecosystems, three severities."""
    folder = tmp_path / "corpus" / "osv"
    folder.mkdir(parents=True)
    for record in _fixture_records():
        text = json.dumps(record, indent=2) + "\n"
        (folder / f"{record['id']}.json").write_text(text, encoding="utf-8")
    return folder


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def rag_settings(corpus_dir: Path, tmp_path: Path, monkeypatch) -> RagSettings:
    """The default settings, with the corpus root and the index directory under tmp_path."""
    for name in list(os.environ):
        if name.startswith("RAG_"):
            monkeypatch.delenv(name)
    return RagSettings(corpus_root=corpus_dir, index_dir=tmp_path / "index")
