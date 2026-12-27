"""The allowlist default follows the deployed tree, never the agents' working clone.

The allowlist is a control. With ``DOC_CACHE_MCP_ALLOWLIST_PATH`` unset (a hand run, an
ecosystem that drops the line) the server must read the copy forge-deploy shipped, beside
the ``doc-sync.py`` that ``~/scripts`` resolves to (vikunja#1874).
"""

from __future__ import annotations

from pathlib import Path

from doc_cache_mcp import config


def _fake_home(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "home"
    deployed_scripts = tmp_path / "deploy" / "x" / "scripts"
    deployed_scripts.mkdir(parents=True)
    home.mkdir()
    (home / "scripts").symlink_to(deployed_scripts)
    # A working clone that must NOT be picked, even though it exists.
    (home / "repos" / "gitea" / "host-forge-scripts").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DOC_CACHE_MCP_ALLOWLIST_PATH", raising=False)
    return home


def test_default_allowlist_is_beside_the_deployed_doc_sync(tmp_path, monkeypatch):
    _fake_home(tmp_path, monkeypatch)

    path = config.Settings(_env_file=None).allowlist_path

    assert path == (tmp_path / "deploy" / "x" / "doc-cache-allowlist.yml").resolve()
    assert "repos/gitea" not in str(path)


def test_default_is_computed_per_settings_not_at_import(tmp_path, monkeypatch):
    """default_factory: the HOME in effect when Settings is built decides, not import time."""
    _fake_home(tmp_path, monkeypatch)

    assert str(tmp_path) in str(config.Settings(_env_file=None).allowlist_path)


def test_explicit_env_value_still_wins(tmp_path, monkeypatch):
    _fake_home(tmp_path, monkeypatch)
    explicit = tmp_path / "audited" / "doc-cache-allowlist.yml"
    monkeypatch.setenv("DOC_CACHE_MCP_ALLOWLIST_PATH", str(explicit))

    assert config.Settings(_env_file=None).allowlist_path == explicit
