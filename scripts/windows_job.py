"""Own a Windows worker tree, including children created by CLI launchers."""
import ctypes as c
from ctypes import wintypes as w
import subprocess
import sys
import time


class Limits(c.Structure):
    _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
                ("min_ws", c.c_size_t), ("max_ws", c.c_size_t), ("active_limit", w.DWORD),
                ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]


class ExtendedLimits(c.Structure):
    _fields_ = [("limits", Limits), ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4)]


class Accounting(c.Structure):
    _fields_ = [("times", c.c_int64 * 4), ("faults", w.DWORD), ("total", w.DWORD),
                ("active", w.DWORD), ("terminated", w.DWORD)]


kernel = c.WinDLL("kernel32", use_last_error=True)


def api(name, result, *args):
    function = getattr(kernel, name)
    function.argtypes, function.restype = args, result
    return function


create = api("CreateJobObjectW", w.HANDLE, c.c_void_p, w.LPCWSTR)
configure = api("SetInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
assign = api("AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
terminate = api("TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)
query = api("QueryInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p)
close = api("CloseHandle", w.BOOL, w.HANDLE)


def check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())
    return ok


class Job:
    def __enter__(self):
        self.handle = check(create(None, None))
        limits = ExtendedLimits()
        limits.limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            check(configure(self.handle, 9, c.byref(limits), c.sizeof(limits)))
        except OSError:
            close(self.handle)
            raise
        return self

    def attach(self, process):
        check(assign(self.handle, int(process._handle)))

    def stop(self):
        check(terminate(self.handle, 1))
        accounting = Accounting()
        deadline = time.monotonic() + 10
        while True:
            check(query(self.handle, 1, c.byref(accounting), c.sizeof(accounting), None))
            if not accounting.active:
                return
            if time.monotonic() >= deadline:
                raise TimeoutError("仍有分支进程退出中，请核查后重试")
            time.sleep(0.03)

    def __exit__(self, *exc):
        close(self.handle)


if __name__ == "__main__":
    # Wait until the supervisor assigns this process to its job before starting
    # the CLI. Read unbuffered so the child inherits the remaining UTF-8 input.
    if sys.stdin.buffer.raw.read(1) != b"+":
        sys.exit(1)
    sys.exit(subprocess.call(sys.argv[1:]))
