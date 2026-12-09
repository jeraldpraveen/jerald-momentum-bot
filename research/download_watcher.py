"""Overnight helper for the browser-side NSE collector.

Every minute: move nse_* files from Downloads into the fundamentals raw folder.
Exits (so the supervising session is notified) when:
  - a file matching --wake-on appears (e.g. a new filing index to queue), or
  - no new file has arrived for --stall-min minutes (collector stopped), or
  - a file matching --done-on appears (the last batch).
"""
import argparse, fnmatch, os, shutil, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--downloads", required=True)
ap.add_argument("--dest", required=True)
ap.add_argument("--wake-on", default="")
ap.add_argument("--done-on", default="")
ap.add_argument("--stall-min", type=float, default=45)
a = ap.parse_args()

last_new = time.time()
while True:
    for name in sorted(os.listdir(a.downloads)):
        if not name.startswith("nse_") or name.endswith(".crdownload") or name.endswith(".tmp"):
            continue
        src = os.path.join(a.downloads, name)
        if time.time() - os.path.getmtime(src) < 5:      # still being written
            continue
        shutil.move(src, os.path.join(a.dest, name))
        last_new = time.time()
        print(time.strftime("%H:%M:%S"), "moved", name, flush=True)
        if a.wake_on and fnmatch.fnmatch(name, a.wake_on):
            print("WAKE: arrived", name, flush=True)
            sys.exit(0)
        if a.done_on and fnmatch.fnmatch(name, a.done_on):
            print("DONE: arrived", name, flush=True)
            sys.exit(0)
    if (time.time() - last_new) / 60 > a.stall_min:
        print(f"STALL: no new file for {a.stall_min} min", flush=True)
        sys.exit(0)
    time.sleep(60)
