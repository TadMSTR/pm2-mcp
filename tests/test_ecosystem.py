"""ecosystem.config.js runs the release, never the checkout.

The file's SECURITY comment records that the entry point and cwd live outside this checkout,
under /opt/venvs/pm2-mcp/current (an earlier review's HA-34 residual). This pins it, so a
revert to a checkout path or a __dirname-relative one fails here. The values are read from
the file's text: no node in the test environment, and each must be a plain string literal.
"""

import re
from pathlib import Path

ECOSYSTEM = Path(__file__).resolve().parent.parent / "ecosystem.config.js"
RELEASE = "/opt/venvs/pm2-mcp/"


def _field(text: str, name: str) -> str:
    found = re.findall(rf'^\s*{name}:\s*"([^"]*)",\s*$', text, flags=re.M)
    assert len(found) == 1, f"expected one literal `{name}:` in ecosystem.config.js, found {found}"
    return found[0]


def test_script_is_in_the_release():
    script = _field(ECOSYSTEM.read_text(), "script")
    assert script.startswith(RELEASE + "current/"), script


def test_cwd_is_outside_the_checkout():
    cwd = _field(ECOSYSTEM.read_text(), "cwd")
    checkout = str(ECOSYSTEM.parent)
    # exactly the release root or under it: a sibling such as /opt/venvs/pm2-mcp-old is not it
    assert cwd == RELEASE.rstrip("/") or cwd.startswith(RELEASE), cwd
    assert not (cwd == checkout or cwd.startswith(checkout + "/")), cwd


def test_no_dirname_paths():
    assert "__dirname" not in re.sub(r"//[^\n]*", "", ECOSYSTEM.read_text())
