"""ngspice in batch mode: a netlist with a .control block in, measurements out. Each run gets its own folder, so the
compatibility mode (.spiceinit ngbehavior) is set per run, never globally."""
import functools
import os
import re
import subprocess
import tempfile

MEAS = re.compile(r"^\s*([A-Za-z_][\w]*)\s*=\s*([-+]?[\d.]+(?:[eE][-+]?\d+)?)", re.M)


@functools.lru_cache(maxsize=1)
def version():
    out = subprocess.run(["ngspice", "-v"], capture_output=True, text=True).stdout
    m = re.search(r"ngspice-(\d+)", out)
    return f"ngspice {m.group(1)}" if m else "ngspice"


def run(netlist, files=None, ngbehavior=None, timeout=600, keep_dir=None):
    """-> {"meas": {name: value}, "log": tail, "ok": bool}. `files` = {name: text} written beside the netlist."""
    with tempfile.TemporaryDirectory() as tmp:
        d = keep_dir or tmp
        os.makedirs(d, exist_ok=True)
        for name, text in (files or {}).items():
            with open(os.path.join(d, name), "w", encoding="latin-1", errors="replace") as f:
                f.write(text)
        if ngbehavior:
            with open(os.path.join(d, ".spiceinit"), "w") as f:
                f.write(f"set ngbehavior={ngbehavior}\n")
        with open(os.path.join(d, "run.cir"), "w", encoding="latin-1", errors="replace") as f:
            f.write(netlist)
        try:
            p = subprocess.run(["ngspice", "-b", "run.cir"], cwd=d, capture_output=True, text=True, timeout=timeout,
                               errors="replace")
            log = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            return {"meas": {}, "log": f"timeout after {timeout} s", "ok": False}
    meas = {k.lower(): float(v) for k, v in MEAS.findall(log)}
    fatal = re.search(r"(?im)^(error|fatal).*$|simulation interrupted|timestep too small", log)
    return {"meas": meas, "log": log[-3000:], "ok": not fatal}
