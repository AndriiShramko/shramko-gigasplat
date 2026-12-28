#!/usr/bin/env python3
"""SageAttention on Windows: its setup.py is written for Linux. This writes setup_win.py beside it, with the flags that Microsoft's compiler understands.

  python scripts/scene/clean/sage_windows.py SAGEATTENTION

SAGEATTENTION is a clone of https://github.com/thu-ml/SageAttention (we used d970424, Apache-2.0). Then, in a window "x64 Native Tools Command Prompt for VS 2022"
(it comes with Microsoft's C++ Build Tools), with the python that has torch, and with the CUDA toolkit installed:

  set DISTUTILS_USE_SDK=1
  cd SAGEATTENTION
  python setup_win.py build_ext --inplace
  pip install triton-windows

Give the folder to run_worldverse.py: --attention sage --sage SAGEATTENTION
"""
import re
import sys
from pathlib import Path


def for_windows(text):
    """The text of setup.py with other flags; an error when it does not look like the one we know."""
    for what, to in ((r'CXX_FLAGS = \["-g", "-O3".*?\]', 'CXX_FLAGS = ["/O2", "/std:c++17", "/DENABLE_BF16", "/EHsc", "/Zc:__cplusplus"]'),
                     (r'"-Xptxas=-v",', '"-allow-unsupported-compiler",\n        "-DENABLE_BF16",'),
                     (r' *CXX_FLAGS \+= \[f"-D_GLIBCXX_USE_CXX11_ABI=\{ABI\}"\]\n', ""),
                     (r' *NVCC_FLAGS \+= \[f"-D_GLIBCXX_USE_CXX11_ABI=\{ABI\}"\]\n', "")):
        text, n = re.subn(what, lambda _: to, text, flags=re.S)
        if n != 1:
            raise ValueError(f"setup.py has changed: {what} is there {n} times, not once")
    return text


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) != 1 or a[0].startswith("-") or not (Path(a[0]) / "setup.py").is_file():
        print(__doc__)
        return 2
    to = Path(a[0]) / "setup_win.py"
    to.write_text(for_windows((Path(a[0]) / "setup.py").read_text(encoding="utf-8")), encoding="utf-8")
    print(f"{to} is written. Next: python setup_win.py build_ext --inplace")
    return 0


if __name__ == "__main__":
    sys.exit(main())
