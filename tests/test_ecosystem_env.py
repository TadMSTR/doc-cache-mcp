"""The PM2 ecosystem file passes exactly two names from forge.env, and nothing else.

``ecosystem.config.js`` parses ``~/.secrets/forge.env`` at load time so the process gets
``INFLUXDB_URL`` and ``INFLUXDB_TOKEN`` (vikunja#1298). That file holds every forge secret,
so the property worth testing is the allowlist: a fixture full of other keys, some of them
names this server reads, must leave the env exactly as it is without the file plus those
two. A spread of the parsed file, or a widened key list, fails here.

The file is loaded by ``node`` itself, the way PM2 loads it. GitHub's ubuntu runners ship
node, so CI runs this rather than skipping it; off CI a host without node skips.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ECOSYSTEM = Path(__file__).resolve().parent.parent / "ecosystem.config.js"
PASSED = {"INFLUXDB_URL", "INFLUXDB_TOKEN"}

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None and not os.environ.get("CI"),
    reason="node not installed (CI must have it, so this never skips there)",
)

FORGE_ENV = """\
# fixture forge.env: every value is a placeholder
INFLUXDB_URL=http://influx.fixture.invalid:8181
INFLUXDB_TOKEN=fixture-influx-token

INFLUXDB_BUCKET=fixture-bucket
INFLUXDB_DATABASE=fixture-wrong-database
CLAUDE_CODE_OAUTH_TOKEN=fixture-oauth-placeholder
GITEA_TOKEN=fixture-gitea-placeholder
DOC_CACHE_MCP_ALLOWLIST_PATH=/fixture/repos/gitea/doc-cache-allowlist.yml
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel.fixture.invalid:4317
"""


def _load_env(home: Path) -> dict[str, str]:
    """Load the ecosystem file under ``node`` with ``home`` as HOME; return apps[0].env."""
    out = subprocess.run(
        [
            "node",
            "-e",
            "process.stdout.write(JSON.stringify(require(process.argv[1]).apps[0].env))",
            str(ECOSYSTEM),
        ],
        # A clean env, as pm2-recreate.sh starts it: nothing here can leak in from the
        # test runner's own environment.
        env={"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(out.stdout)


def _home(tmp_path: Path, name: str, forge_env: str | None) -> Path:
    home = tmp_path / name
    (home / ".secrets").mkdir(parents=True)
    if forge_env is not None:
        (home / ".secrets" / "forge.env").write_text(forge_env, encoding="utf-8")
    return home


def test_only_the_two_named_keys_pass_through(tmp_path):
    baseline = _load_env(_home(tmp_path, "bare", None))
    env = _load_env(_home(tmp_path, "full", FORGE_ENV))

    # Exactly the no-file env plus the two names: no other forge.env key got in.
    assert set(env) == set(baseline) | PASSED
    assert env["INFLUXDB_URL"] == "http://influx.fixture.invalid:8181"
    assert env["INFLUXDB_TOKEN"] == "fixture-influx-token"
    assert {k for k in env if k.startswith("INFLUX")} == PASSED | {"INFLUXDB_DATABASE"}
    for key in ("INFLUXDB_BUCKET", "CLAUDE_CODE_OAUTH_TOKEN", "GITEA_TOKEN"):
        assert key not in env, key
    assert "fixture" not in json.dumps({k: v for k, v in env.items() if k not in PASSED})


# The security-relevant assignments, pinned by value (a reverted line would otherwise fall
# back to a default without a word): the audited allowlist copy, the loopback bind, and
# the database Grafana reads.
PINNED = {
    "DOC_CACHE_MCP_ALLOWLIST_PATH": "/home/ted/deploy/host-forge-scripts/doc-cache-allowlist.yml",
    "DOC_CACHE_MCP_HOST": "127.0.0.1",
    "INFLUXDB_DATABASE": "forge",
}


@pytest.mark.parametrize("forge_env", [None, FORGE_ENV], ids=["no-file", "full-file"])
def test_security_relevant_values_are_pinned(tmp_path, forge_env):
    """Also proves a same-named key in forge.env cannot replace what the file sets."""
    env = _load_env(_home(tmp_path, "h", forge_env))

    for key, value in PINNED.items():
        assert env[key] == value, key


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            "INFLUXDB_URL=http://influx.fixture.invalid:8181 # inline note",
            "http://influx.fixture.invalid:8181",
        ),
        (
            "INFLUXDB_URL=http://influx.fixture.invalid:8181\t# tab note",
            "http://influx.fixture.invalid:8181",
        ),
        ('INFLUXDB_URL="http://influx.fixture.invalid:8181"', "http://influx.fixture.invalid:8181"),
        (
            "INFLUXDB_URL='http://influx.fixture.invalid:8181' # note",
            "http://influx.fixture.invalid:8181",
        ),
        (
            'INFLUXDB_URL="http://h.fixture.invalid/#frag # kept"',
            "http://h.fixture.invalid/#frag # kept",
        ),
        ("INFLUXDB_URL=http://h.fixture.invalid/#frag", "http://h.fixture.invalid/#frag"),
    ],
    ids=[
        "space-comment",
        "tab-comment",
        "double-quoted",
        "single-quoted-comment",
        "hash-in-quotes",
        "hash-no-space",
    ],
)
def test_parser_strips_inline_comments_and_quotes(tmp_path, line, expected):
    env = _load_env(_home(tmp_path, "c", line + "\n"))

    assert env["INFLUXDB_URL"] == expected


@pytest.mark.parametrize(
    "text",
    [
        'INFLUXDB_TOKEN="fixture-first-half\nfixture-second-half"\n',
        "INFLUXDB_TOKEN='fixture-unterminated\n",
    ],
    ids=["multi-line-quoted", "unterminated-quote"],
)
def test_a_quote_that_never_closes_leaves_the_key_unset(tmp_path, text):
    env = _load_env(
        _home(tmp_path, "q", "INFLUXDB_URL=http://influx.fixture.invalid:8181\n" + text)
    )

    assert "INFLUXDB_TOKEN" not in env
    assert env["INFLUXDB_URL"] == "http://influx.fixture.invalid:8181"


def test_missing_file_starts_with_metrics_unset(tmp_path):
    env = _load_env(_home(tmp_path, "bare", None))

    assert "INFLUXDB_URL" not in env
    assert "INFLUXDB_TOKEN" not in env
    assert env["INFLUXDB_DATABASE"] == "forge"


def test_empty_or_absent_keys_are_left_unset(tmp_path):
    env = _load_env(_home(tmp_path, "partial", "INFLUXDB_URL=\nGITEA_TOKEN=fixture-x\n"))

    assert "INFLUXDB_URL" not in env
    assert "INFLUXDB_TOKEN" not in env
    assert "GITEA_TOKEN" not in env


def _home_with_unreadable_env(tmp_path: Path, name: str) -> Path:
    # A directory where the file should be: readFileSync throws EISDIR for every uid,
    # root included, so this stands in for a mode or ownership change that CI can't
    # reproduce as root.
    home = _home(tmp_path, name, None)
    (home / ".secrets" / "forge.env").mkdir()
    return home


def test_unreadable_file_still_loads_with_metrics_unset(tmp_path):
    """An existing but unreadable forge.env must not stop PM2 loading the file: the
    credential is optional, so the server starts and reports metrics off."""
    env = _load_env(_home_with_unreadable_env(tmp_path, "unreadable"))

    assert "INFLUXDB_URL" not in env
    assert "INFLUXDB_TOKEN" not in env
    for key, value in PINNED.items():
        assert env[key] == value, key
