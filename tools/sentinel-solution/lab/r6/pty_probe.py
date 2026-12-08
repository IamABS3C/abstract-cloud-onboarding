#!/usr/bin/env python3
"""Round 6: where does the interactive menu's extra input come from? (mode:interactive-local-pty, evidence 545)

Runs the menu in a pseudo-terminal this script owns, so every byte the process could read is a byte written here, and
logs both directions. It answers nothing the tool asks of the terminal unless --answer-dsr is given, in which case each
cursor position request (ESC [ 6 n) gets a reply, as a real terminal would. The keys sent are exactly: Enter (Setup
checks), Enter (Check), then Q u i t and Enter once the cursor sits on (Quit). The tool's own log then says which picks it
read. Usage:
  python3 pty_probe.py SETTINGS REPORTDIR OUTFILE [--answer-dsr]
"""
import os, pty, re, select, sys, time

PWSH = "/usr/local/microsoft/powershell/7/pwsh"
AS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "cli", "lab", "as.ps1")
settings, rdir, outfile = sys.argv[1:4]
answer = "--answer-dsr" in sys.argv
pid, fd = pty.fork()
if pid == 0:
    os.environ["TERM"] = "xterm-256color"; os.environ["COLUMNS"] = "140"; os.environ["LINES"] = "45"
    os.execv(PWSH, [PWSH, "-NoProfile", "-File", AS, "--settings", settings, "--report-dir", rdir, "--no-update-check", "--engine", "cli"])
import fcntl, struct, termios
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 140, 0, 0))
screen = b""; sent = []; dsr = 0; t0 = time.time()
log = open(outfile, "w")


def pump(secs):
    global screen, dsr
    end = time.time() + secs
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.1)
        if not r:
            continue
        try:
            b = os.read(fd, 65536)
        except OSError:
            return False
        if not b:
            return False
        n = b.count(b"\x1b[6n")
        dsr += n
        if answer and n:
            for _ in range(n):
                os.write(fd, b"\x1b[1;1R"); sent.append((round(time.time() - t0, 2), "ESC[1;1R (DSR reply)"))
        screen += b
    return True


def wait_for(pat, secs):
    end = time.time() + secs
    start = len(screen)
    while time.time() < end:
        if re.search(pat, re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", screen[start:])):
            return True
        if not pump(0.5):
            return False
    return False


def send(b, label):
    os.write(fd, b); sent.append((round(time.time() - t0, 2), label))


steps = [(rb"Setup checks", b"\r", "Enter"), (rb"Check", b"\r", "Enter"), (rb"Main menu\s+\(type to search\)", None, None)]
ok = True
for pat, key, label in steps:
    if not wait_for(pat, 240):
        ok = False; log.write(f"TIMEOUT waiting for {pat!r}\n"); break
    pump(1.5)
    if key:
        send(key, label)
if ok:
    for k in "Quit":
        send(k.encode(), k); pump(0.4)
    wait_for(rb">[^\r\n]{0,40}\(Quit\)", 30)
    pump(0.5)
    send(b"\r", "Enter")
    pump(20)
log.write(f"answer DSR: {answer}\ncursor position requests (ESC[6n) the tool wrote: {dsr}\nbytes sent to the tool, in order:\n")
for t, l in sent:
    log.write(f"  {t:7.2f}s  {l}\n")
log.close()
try:
    os.kill(pid, 9)
except OSError:
    pass
print(open(outfile).read())
