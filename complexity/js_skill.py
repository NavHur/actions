"""An installed copy of the complexity skill, as the JS tests run it: the scripts, the pinned oxlint, and the pbp
rules installed as the `@navhur/oxlint-rules` package beside them.

oxlint.py downloads the pinned oxlint from the npm registry, so this needs network and node.
"""

from __future__ import annotations

import functools
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "skill" / "scripts"
RULES = HERE.parent / "oxlint-rules"
PLUGIN = RULES / "pbp.mjs"
_SCRATCH = []  # keeps the installed copy until the interpreter exits


@functools.cache
def installed_skill() -> Path:
    scratch = tempfile.TemporaryDirectory()
    _SCRATCH.append(scratch)
    skill = Path(scratch.name).resolve() / "skill"
    shutil.copytree(HERE / "skill", skill, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
    subprocess.run([sys.executable, str(HERE / "oxlint.py"), str(skill)], check=True, capture_output=True)
    package = skill / "node_modules" / "@navhur" / "oxlint-rules"
    package.mkdir(parents=True)
    for name in ("pbp.mjs", "function-identity.mjs"):  # pbp.mjs imports the second
        shutil.copy2(RULES / name, package)
    return skill
