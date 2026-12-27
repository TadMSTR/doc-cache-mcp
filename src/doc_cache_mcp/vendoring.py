"""Generate the vendored copy of :mod:`doc_cache_mcp.allowlist` that ``doc-sync.py`` imports.

``doc-sync.py`` runs from its own venv (``/opt/venvs/doc-sync``) and imports the allowlist
as a plain top-level module sitting next to it, so a copy of the policy has to exist in
``host-forge-scripts/scripts/``. Keeping that copy correct is a real problem: the two files
live in different git repos and either one can be opened in an ordinary editor.

**This used to be a hard link, and that failed silently — twice.** Any atomic-replace write
(write-new-then-rename, which is what most editors and formatters do) severs a hard link
without warning, after which the two files drift with nothing to notice. The link is not
recoverable by the thing that broke it, and a severed link looks exactly like a working one
until you stat the inodes.

So the copy is *generated* instead. The generated file carries a header saying so, and
``tests/test_vendored_allowlist_sync.py`` compares the on-disk copy against a fresh
regeneration rather than against a stored byte-copy. Drift is then a test failure with an
obvious fix, and editing the wrong file is caught rather than silently honoured.

Regenerate after any change to ``allowlist.py``, into a host-forge/scripts **working clone
or worktree**, never the deployed tree::

    python -m doc_cache_mcp.vendoring --write --dest <clone>/scripts/doc_cache_allowlist.py

The vendored copy lives in a different repo (``host-forge/scripts``) — commit it there and
let forge-deploy ship it. ``--write`` refuses any destination under ``~/deploy/``.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

#: The copy ``doc-sync.py`` actually imports. Since deploy-standard p4 ``~/scripts`` is a
#: symlink into the deploy-only clone (``~/deploy/host-forge-scripts/scripts``), which only
#: forge-deploy moves. Read it (the drift check, the default for a check without
#: ``--write``); never write it — a write there lands outside any PR, and the next deploy
#: finds the tree dirty or overwrites it.
DEPLOYED_VENDORED_PATH = Path.home() / "scripts" / "doc_cache_allowlist.py"

#: Writes are refused anywhere under here: the deploy-only clones live in it.
DEPLOY_ROOT = Path.home() / "deploy"

#: Prepended to the generated copy. Comments before the module docstring do not displace
#: it — ``allowlist.__doc__`` is unchanged in the vendored module.
_HEADER = """\
# ======================================================================================
# GENERATED FILE — DO NOT EDIT.
#
# Vendored copy of doc_cache_mcp/allowlist.py, so doc-sync.py can enforce the same
# source-URL allowlist policy at fetch time that doc-cache-mcp enforces at add time.
#
#   Edit instead:  doc-cache-mcp/src/doc_cache_mcp/allowlist.py
#   Regenerate:    python -m doc_cache_mcp.vendoring --write
#
# doc-cache-mcp's tests/test_vendored_allowlist_sync.py regenerates this file in memory
# and fails if the result differs from what is on disk. An edit made here rather than to
# the source will be reported as drift, not silently kept.
#
# This was previously kept in sync by a hard link. That is not a workable mechanism:
# atomic-replace writes sever hard links silently, and it drifted twice before this
# generator replaced it.
# ======================================================================================

"""


def source_path() -> Path:
    """Absolute path to the in-package allowlist module — the single source of truth."""
    from . import allowlist

    return Path(allowlist.__file__)


def render_vendored(source_text: str | None = None) -> str:
    """Return the exact text the vendored copy should contain.

    Both the writer and the drift test go through here, so there is one definition of
    "correct" rather than two that can disagree.
    """
    if source_text is None:
        source_text = source_path().read_text(encoding="utf-8")
    return _HEADER + source_text


class DeployedTreeError(ValueError):
    """The destination resolves into the deployed tree, which only forge-deploy writes."""


def _refuse_deployed_tree(dest: Path) -> None:
    """Refuse a destination that resolves under ``DEPLOY_ROOT``.

    A guard against mistakes, not a security boundary: it assumes no concurrent writer.
    The check resolves ``dest`` and the write then goes by the unresolved path, so a link
    swapped in between would not be seen. Anything that could swap one runs as the same
    user and could write ``~/deploy`` directly.
    """
    # resolve() follows every symlink, so ~/scripts/... (a link into ~/deploy) is caught,
    # and so is a path that only reaches ~/deploy through a link further up.
    resolved = dest.resolve()
    if resolved.is_relative_to(DEPLOY_ROOT.resolve()):
        raise DeployedTreeError(
            f"refusing to write {dest} (resolves to {resolved}, under {DEPLOY_ROOT}): "
            "that is the deployed tree. Write into a host-forge/scripts working clone "
            "or worktree and ship it through a PR and forge-deploy."
        )


def write_vendored(dest: Path) -> tuple[Path, bool]:
    """Write the vendored copy. Returns ``(path, changed)``.

    Writes only when the content differs, so a no-op regeneration leaves the mtime alone
    and does not look like a change to git or to the daily cron. Raises
    :class:`DeployedTreeError` for a destination under ``~/deploy/``.
    """
    _refuse_deployed_tree(dest)
    rendered = render_vendored()
    if dest.exists() and dest.read_text(encoding="utf-8") == rendered:
        return dest, False

    # Write-then-rename (FW-01). A torn write here would leave doc-sync.py importing a
    # syntactically broken allowlist — which fails closed, but noisily and at 03:00.
    #
    # Note the irony: atomic replace is what severed the hard link this generator
    # replaced. That is no longer a hazard precisely because there is no link to sever —
    # the whole point of generating the file is that its identity does not matter, only
    # its contents.
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(rendered, encoding="utf-8")
    os.replace(tmp, dest)
    return dest, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m doc_cache_mcp.vendoring",
        description="Generate the vendored doc_cache_allowlist.py that doc-sync.py imports.",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write the file; without this, only report whether it is up to date",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help=(
            "path of the vendored copy. Required with --write, and must be in a "
            "host-forge/scripts working clone or worktree, never under ~/deploy/. "
            f"Without --write it defaults to the deployed copy ({DEPLOYED_VENDORED_PATH})"
        ),
    )
    args = parser.parse_args(argv)

    if not args.write:
        dest = args.dest or DEPLOYED_VENDORED_PATH
        rendered = render_vendored()
        if dest.exists() and dest.read_text(encoding="utf-8") == rendered:
            print(f"up to date: {dest}")
            return 0
        print(f"OUT OF DATE: {dest} — regenerate it in a working clone with --write --dest")
        return 1

    if args.dest is None:
        parser.error("--write needs --dest: a host-forge/scripts working clone or worktree path")
    try:
        dest, changed = write_vendored(args.dest)
    except DeployedTreeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{'wrote' if changed else 'unchanged'}: {dest}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
