"""``vendoring --write`` never writes into the deployed tree.

Since deploy-standard p4 ``~/scripts`` links into ``~/deploy/host-forge-scripts``, which
only forge-deploy moves. The old default destination was ``~/scripts/...``, so a bare
``--write`` changed the deployed tree outside any PR. ``--write`` now needs ``--dest`` and
refuses anything that resolves under ``~/deploy/``.

Unlike ``test_vendored_allowlist_sync.py`` these do not need the forge copy, so they run in
CI.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from doc_cache_mcp import vendoring


@pytest.fixture
def deploy_root(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "home" / "deploy"
    (root / "host-forge-scripts" / "scripts").mkdir(parents=True)
    monkeypatch.setattr(vendoring, "DEPLOY_ROOT", root)
    return root


def test_write_without_dest_exits_nonzero(deploy_root, capsys):
    with pytest.raises(SystemExit) as exc:
        vendoring.main(["--write"])
    assert exc.value.code != 0
    assert "--dest" in capsys.readouterr().err


def test_write_under_deploy_exits_nonzero_and_writes_nothing(deploy_root, capsys):
    dest = deploy_root / "host-forge-scripts" / "scripts" / "doc_cache_allowlist.py"

    assert vendoring.main(["--write", "--dest", str(dest)]) != 0
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".tmp").exists()
    assert "deployed tree" in capsys.readouterr().err


def test_write_through_a_symlink_into_deploy_is_refused(deploy_root, tmp_path):
    """``~/scripts/...`` is the path people type; it reaches ~/deploy only via the link."""
    link = tmp_path / "home" / "scripts"
    link.symlink_to(deploy_root / "host-forge-scripts" / "scripts")
    dest = link / "doc_cache_allowlist.py"

    assert vendoring.main(["--write", "--dest", str(dest)]) != 0
    assert not dest.exists()


def test_write_vendored_refuses_deploy_when_called_directly(deploy_root):
    dest = deploy_root / "host-forge-scripts" / "scripts" / "doc_cache_allowlist.py"

    with pytest.raises(vendoring.DeployedTreeError):
        vendoring.write_vendored(dest)
    assert not dest.exists()


def test_a_sibling_that_shares_the_deploy_prefix_is_not_refused(deploy_root, tmp_path):
    """~/deploy2 is not under ~/deploy: a string-prefix check would refuse it."""
    sibling = tmp_path / "home" / "deploy2"
    sibling.mkdir()
    dest = sibling / "doc_cache_allowlist.py"

    assert vendoring.main(["--write", "--dest", str(dest)]) == 0
    assert dest.read_text(encoding="utf-8") == vendoring.render_vendored()


def test_write_to_a_working_clone_writes_the_rendered_copy(deploy_root, tmp_path, capsys):
    clone_scripts = tmp_path / "repos" / "host-forge-scripts" / "scripts"
    clone_scripts.mkdir(parents=True)
    dest = clone_scripts / "doc_cache_allowlist.py"

    assert vendoring.main(["--write", "--dest", str(dest)]) == 0
    assert dest.read_text(encoding="utf-8") == vendoring.render_vendored()
    assert f"wrote: {dest}" in capsys.readouterr().out


def test_check_without_write_may_read_the_deployed_copy(deploy_root, monkeypatch):
    """Read-only use keeps its default: the drift check reads what doc-sync.py imports."""
    deployed = deploy_root / "host-forge-scripts" / "scripts" / "doc_cache_allowlist.py"
    deployed.write_text(vendoring.render_vendored(), encoding="utf-8")
    monkeypatch.setattr(vendoring, "DEPLOYED_VENDORED_PATH", deployed)

    assert vendoring.main([]) == 0
