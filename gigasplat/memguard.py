"""Memory guard for every Blender (and heavy helper) that Gigasplat starts.

Why: on 2026-12-20 a 65-frame web walk imported into the open Studio window plus a numpy analysis next to it froze a
16 GB laptop with about 3 GB free; a 60 GB page file let Windows thrash instead of failing, and the maintainer had to
reboot. Rules here:

1. Every child runs inside a Windows Job Object with a committed-memory limit per process
   (JOB_OBJECT_LIMIT_PROCESS_MEMORY, ctypes, no new dependency). An allocation past the limit fails inside the child
   (Python: MemoryError; Blender: "out of memory" and usually an exit) and the machine stays usable. Default
   min(6 GB, 40 % of physical RAM); ``GIGASPLAT_MEM_LIMIT_GB`` or the ``limit_bytes`` argument overrides. The job
   is not kill-on-close: the Studio window outlives the command that started it. Elsewhere: RLIMIT_AS.
2. ``preflight`` estimates an import (points x bytes per point + splats x bytes per splat) and refuses anything over
   the display budget (2 M points per scene in total) or over the limit.
3. ``require_free`` stops a heavy step with a clear message when less than 2 GB of RAM is available.

CLI: ``python -m gigasplat.memguard [--limit-gb N] [--min-free-gb N] -- <command ...>`` runs one command under the
limit and prints its peak committed memory.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

GB = 1024 ** 3
DEFAULT_CAP_BYTES = 6 * GB
DEFAULT_SHARE = 0.40
MIN_FREE_BYTES = 2 * GB
STUDIO_BACKSTOP_BYTES = 8 * GB      # Studio windows: only a runaway hits this hard limit; gigasplat.studio.watchdog
                                    # closes the window softly (save, quit) when the machine runs low
DISPLAY_POINTS = 2_000_000          # points (frame clouds + splats) one scene may show
BYTES_PER_POINT = 160               # extension point cloud: position + 7 float attributes + RGBA, evaluated copy, GPU
BYTES_PER_SPLAT = 400               # native splat object: position, scale, rotation, colour, SH, evaluated copy, GPU
ENV_LIMIT = "GIGASPLAT_MEM_LIMIT_GB"
ENV_MIN_FREE = "GIGASPLAT_MIN_FREE_GB"


class MemoryBudgetError(RuntimeError):
    """A heavy step was refused before it started (not enough free RAM, or over the display budget)."""


# ------------------------------------------------------------------------------------------------ machine memory
def memory_status() -> dict:
    """{'total': bytes, 'available': bytes} of physical RAM."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(st)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            raise OSError("GlobalMemoryStatusEx failed")
        return {"total": int(st.ullTotalPhys), "available": int(st.ullAvailPhys)}
    page = os.sysconf("SC_PAGE_SIZE")
    avail = os.sysconf("SC_AVPHYS_PAGES") * page
    return {"total": os.sysconf("SC_PHYS_PAGES") * page, "available": avail}


def default_limit_bytes(total: int | None = None) -> int:
    """``GIGASPLAT_MEM_LIMIT_GB`` if set, else min(6 GB, 40 % of physical RAM)."""
    env = os.environ.get(ENV_LIMIT)
    if env:
        return int(float(env) * GB)
    total = memory_status()["total"] if total is None else total
    return int(min(DEFAULT_CAP_BYTES, DEFAULT_SHARE * total))


def require_free(what: str, min_bytes: int | None = None) -> int:
    """Raise MemoryBudgetError when less than ``min_bytes`` (default 2 GB, ``GIGASPLAT_MIN_FREE_GB``) is available."""
    if min_bytes is None:
        env = os.environ.get(ENV_MIN_FREE)
        min_bytes = int(float(env) * GB) if env else MIN_FREE_BYTES
    avail = memory_status()["available"]
    if avail < min_bytes:
        raise MemoryBudgetError(
            f"{what}: only {avail / GB:.1f} GB of RAM free, need {min_bytes / GB:.1f} GB. Close programs (browser tabs, "
            f"other Blender windows) and run it again; nothing was started.")
    return avail


def preflight(points: int, splats: int = 0, budget_points: int = DISPLAY_POINTS,
              limit_bytes: int | None = None) -> dict:
    """Estimate an import and refuse it over the display budget or the memory limit."""
    est = int(points) * BYTES_PER_POINT + int(splats) * BYTES_PER_SPLAT
    limit = default_limit_bytes() if limit_bytes is None else int(limit_bytes)
    total = int(points) + int(splats)
    if total > budget_points:
        raise MemoryBudgetError(
            f"import of {points:,} points + {splats:,} splats is over the display budget of {budget_points:,}; "
            f"decimate the clouds (fewer points per frame) or the splats")
    if est > 0.8 * limit:
        raise MemoryBudgetError(f"import needs about {est / GB:.1f} GB, over 80 % of the {limit / GB:.1f} GB limit")
    return {"points": int(points), "splats": int(splats), "estimate_bytes": est, "limit_bytes": limit}


# ------------------------------------------------------------------------------------------------ Windows job object
if os.name == "nt":
    from ctypes import wintypes

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                       "OtherOperationCount", "ReadTransferCount",
                                                       "WriteTransferCount", "OtherTransferCount")]

    class _BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _K32.CreateJobObjectW.restype = wintypes.HANDLE
    _K32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _K32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _K32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                               ctypes.c_void_p]
    _K32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _NTDLL = ctypes.WinDLL("ntdll")
    _NTDLL.NtResumeProcess.argtypes = [wintypes.HANDLE]
    _EXT_INFO = 9                      # JobObjectExtendedLimitInformation
    LIMIT_PROCESS_MEMORY = 0x00000100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY (no KILL_ON_JOB_CLOSE on purpose)
    LIMIT_BREAKAWAY_OK = 0x00000800    # a child may leave the job when it asks (the Studio window, see popen_limited)
    CREATE_BREAKAWAY_FROM_JOB = 0x01000000

    class _PMC_EX(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                           "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                                           "PrivateUsage")]

    _K32.OpenProcess.restype = wintypes.HANDLE
    _K32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _K32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _K32.CloseHandle.argtypes = [wintypes.HANDLE]
    _K32.CreateFileW.restype = wintypes.HANDLE
    _K32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
    _PSAPI = ctypes.WinDLL("psapi", use_last_error=True)
    _PSAPI.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]


class Job:
    """A job object with a per-process committed-memory limit (Windows); a no-op holder elsewhere."""

    def __init__(self, limit_bytes: int):
        self.limit = int(limit_bytes)
        self.handle = None
        if os.name != "nt":
            return
        h = _K32.CreateJobObjectW(None, None)
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = LIMIT_PROCESS_MEMORY | LIMIT_BREAKAWAY_OK
        info.ProcessMemoryLimit = self.limit
        if not _K32.SetInformationJobObject(h, _EXT_INFO, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.handle = h

    def assign(self, process_handle) -> None:
        if self.handle and not _K32.AssignProcessToJobObject(self.handle, int(process_handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def peak_bytes(self) -> int | None:
        """Peak committed memory of any process in the job (Windows), else None."""
        if not self.handle:
            return None
        info = _EXTENDED_LIMIT()
        if not _K32.QueryInformationJobObject(self.handle, _EXT_INFO, ctypes.byref(info), ctypes.sizeof(info), None):
            return None
        return int(info.PeakProcessMemoryUsed)

    def limit_flags(self) -> int | None:
        if not self.handle:
            return None
        info = _EXTENDED_LIMIT()
        _K32.QueryInformationJobObject(self.handle, _EXT_INFO, ctypes.byref(info), ctypes.sizeof(info), None)
        return int(info.BasicLimitInformation.LimitFlags)


def _posix_limit(limit_bytes):
    def apply():  # pragma: no cover - not on the Windows laptop
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
    return apply


def popen_limited(cmd, limit_bytes: int | None = None, breakaway: bool = False, **kwargs) -> subprocess.Popen:
    """``subprocess.Popen`` whose process (and its children) cannot commit more than ``limit_bytes``.

    Windows: started suspended, put in the job, then resumed, so not one allocation escapes the limit. The job handle
    is kept on the returned object (``proc.gigasplat_job``); closing it does not end the process. ``breakaway``: the
    process leaves the job of its parent first (a Studio window started by a command that itself runs under
    ``python -m gigasplat.memguard --limit-gb 3`` must not inherit that tight limit); ``proc.gigasplat_breakaway``
    tells whether it could (a parent job that does not allow it keeps its limit)."""
    limit = default_limit_bytes() if limit_bytes is None else int(limit_bytes)
    if os.name != "nt":
        proc = subprocess.Popen(cmd, preexec_fn=_posix_limit(limit), **kwargs)  # noqa: PLW1509
        proc.gigasplat_job = Job(limit)
        proc.gigasplat_breakaway = False
        return proc
    job = Job(limit)
    flags = kwargs.pop("creationflags", 0) | 0x00000004  # CREATE_SUSPENDED
    broke = False
    if breakaway:
        try:
            proc = subprocess.Popen(cmd, creationflags=flags | CREATE_BREAKAWAY_FROM_JOB, **kwargs)
            broke = True
        except OSError:  # the parent's job does not allow breakaway: start inside it
            proc = subprocess.Popen(cmd, creationflags=flags, **kwargs)
    else:
        proc = subprocess.Popen(cmd, creationflags=flags, **kwargs)
    proc.gigasplat_breakaway = broke
    try:
        job.assign(proc._handle)
    except OSError:
        proc.kill()
        raise
    finally:
        _NTDLL.NtResumeProcess(int(proc._handle))
    proc.gigasplat_job = job
    return proc


def process_private_bytes(pid: int) -> int | None:
    """Committed private bytes of a running process (Windows), else None (gone, no access or not Windows)."""
    if os.name != "nt":
        return None
    h = _K32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        pmc = _PMC_EX()
        pmc.cb = ctypes.sizeof(pmc)
        ok = _PSAPI.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
        return int(pmc.PrivateUsage) if ok else None
    finally:
        _K32.CloseHandle(h)


def process_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
        except OSError:
            return False
        return True
    h = _K32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_K32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        _K32.CloseHandle(h)


def append_open(path):
    """A text file opened for appending that several processes can share: on Windows the handle has only
    FILE_APPEND_DATA access, so every write lands at the end of the file whoever else writes to it (Blender's console
    and the Studio watchdog both write studio.log)."""
    if os.name != "nt":
        return open(path, "a", encoding="utf-8")  # noqa: SIM115 - O_APPEND is atomic on POSIX
    import msvcrt

    h = _K32.CreateFileW(str(path), 0x0004 | 0x00100000, 0x7, None, 4, 0x80, None)  # APPEND_DATA|SYNCHRONIZE, OPEN_ALWAYS
    if h in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    fd = msvcrt.open_osfhandle(h, os.O_WRONLY | os.O_APPEND)
    return open(fd, "a", encoding="utf-8", buffering=1)  # noqa: SIM115


def run_limited(cmd, limit_bytes: int | None = None, timeout=None, **kwargs) -> subprocess.CompletedProcess:
    """``subprocess.run`` under the limit (``capture_output``, ``text`` etc. as usual); ``.peak_bytes`` on the result."""
    if kwargs.pop("capture_output", False):
        kwargs["stdout"] = kwargs["stderr"] = subprocess.PIPE
    proc = popen_limited(cmd, limit_bytes, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        proc.kill()
        e.stdout, e.stderr = proc.communicate()
        raise
    res = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    res.peak_bytes = proc.gigasplat_job.peak_bytes()
    res.limit_bytes = proc.gigasplat_job.limit
    return res


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print("usage: python -m gigasplat.memguard [--limit-gb N] [--min-free-gb N] -- command ...", file=sys.stderr)
        return 2
    cut = argv.index("--")
    opts, cmd = argv[:cut], argv[cut + 1:]
    limit = int(float(opts[opts.index("--limit-gb") + 1]) * GB) if "--limit-gb" in opts else default_limit_bytes()
    min_free = int(float(opts[opts.index("--min-free-gb") + 1]) * GB) if "--min-free-gb" in opts else None
    try:
        require_free(" ".join(cmd)[:80], min_free)
    except MemoryBudgetError as e:
        print(f"gigasplat memguard: {e}", file=sys.stderr)
        return 3
    t0 = time.perf_counter()
    res = run_limited(cmd, limit)
    peak = res.peak_bytes
    print(f"gigasplat memguard: exit {res.returncode}, limit {limit / GB:.2f} GB, peak committed "
          f"{'n/a' if peak is None else f'{peak / GB:.2f} GB'}, {time.perf_counter() - t0:.0f} s", file=sys.stderr)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
