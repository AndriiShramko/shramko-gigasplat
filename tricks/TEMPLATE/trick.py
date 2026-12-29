#!/usr/bin/env python3
"""FILL IN: one sentence, what it does.

  python tricks/TRICK-NAME/trick.py FILL IN: a call that works
"""
from __future__ import annotations

import argparse


def answer(numbers: list[float]) -> float:
    """FILL IN: the one thing that helped, as a function that takes data and returns a result. Give it a better name."""
    return max(numbers)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("numbers", type=float, nargs="+", help="FILL IN")
    a = p.parse_args(argv)
    print(answer(a.numbers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
