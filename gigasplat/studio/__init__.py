"""Gigasplat Studio (S11): a Blender sidebar panel for people who do not use Blender or a terminal.

- ``host.py``: scene YAML operations run by the venv Python (``python -m gigasplat.studio.host <op> <args.json>``);
  they use the same ``scene.py`` / ``detail`` functions as the CLI.
- ``summary.py``: the panel's estimate lines from ``gigasplat estimate --json`` (pure Python, also used inside Blender).
- ``addon.py``: the Blender add-on (sidebar tab "Gigasplat"); every long action runs a CLI command as a background
  process, so Blender's window never waits.
- ``launch.py``: ``gigasplat studio`` (Blender with the add-on registered by ``startup.py``) and ``--install-addon``.
"""
