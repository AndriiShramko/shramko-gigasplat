"""Output folder and name tag of the web-import scripts (one place for every script).

Folder, first match wins: `--out DIR` (or `--out=DIR`) on the command line, the environment variable
WEB_IMPORT_OUT, the first positional argument (the old usage), else `work/web` (his mexica walk; the default is
unchanged). Blender scripts pass their arguments after `--`; only those count.

Tag: the prefix of the scene, collection, camera and .blend names. WEB_IMPORT_TAG if set; else "web" for a folder
named `web`, and the folder name without a leading `web_` otherwise (`work/web_t2` -> "t2" -> t2_light.blend).
"""
from __future__ import annotations

import os
import pathlib
import sys

DEFAULT = "work/web"


def _args(argv):
    argv = list(sys.argv if argv is None else argv)
    return argv[argv.index("--") + 1:] if "--" in argv else argv[1:]


def out_dir(argv=None) -> pathlib.Path:
    args = _args(argv)
    for k, a in enumerate(args):
        if a == "--out" and k + 1 < len(args):
            return pathlib.Path(args[k + 1])
        if a.startswith("--out="):
            return pathlib.Path(a.split("=", 1)[1])
    if os.environ.get("WEB_IMPORT_OUT"):
        return pathlib.Path(os.environ["WEB_IMPORT_OUT"])
    pos = [a for a in args if not a.startswith("--")]
    return pathlib.Path(pos[0] if pos else DEFAULT)


def tag(out: pathlib.Path) -> str:
    if os.environ.get("WEB_IMPORT_TAG"):
        return os.environ["WEB_IMPORT_TAG"]
    name = pathlib.Path(out).resolve().name
    if name == "web":
        return "web"
    return name[4:] if name.startswith("web_") and len(name) > 4 else name
