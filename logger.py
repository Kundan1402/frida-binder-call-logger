#!/usr/bin/env python3
"""
logger.py - run binder_logger.js inside an app and save every Binder call.

    python logger.py com.example.insecurenotes            # spawn the app
    python logger.py com.android.settings --attach        # attach to a running app
    python logger.py <package> --seconds 60 --no-native

Output:  logs/<package>_<time>.jsonl   (one JSON object per Binder call)
Then:    python report.py logs/<file>.jsonl
"""
import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

import frida

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--attach", action="store_true", help="attach to running app instead of spawning")
    ap.add_argument("--seconds", type=int, default=45, help="how long to log (default 45)")
    ap.add_argument("--no-native", action="store_true", help="only the Java hook")
    args = ap.parse_args()

    src = (HERE / "binder_logger.js").read_text(encoding="utf-8")
    if args.no_native:
        src = src.replace("nativeHook: true", "nativeHook: false")

    dev = frida.get_usb_device(timeout=10)       # emulator shows up as a USB device
    if args.attach:
        session = dev.attach(args.package)
        pid = None
    else:
        pid = dev.spawn([args.package])
        session = dev.attach(pid)

    out_dir = HERE / "logs"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / f"{args.package}_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"
    out = out_path.open("w", encoding="utf-8")
    count = {"java": 0, "native": 0}

    stopping = threading.Event()

    def on_message(msg, _data):
        if stopping.is_set():
            return
        if msg["type"] == "error":
            print("[script error]", msg.get("description"))
            return
        p = msg["payload"]
        if p.get("layer") in ("info", "error"):
            print(f"[{p['layer']}] {p['msg']}")
            return
        count[p["layer"]] += 1
        out.write(json.dumps(p) + "\n")
        if p["layer"] == "java":
            name = p.get("method") or f"code {p['code']}"
            print(f"{p['service']:<45} {name:<32} {p['size']:>6} B {'(oneway)' if p['oneway'] else ''}")

    script = session.create_script(src)
    script.on("message", on_message)
    script.load()
    if pid is not None:
        dev.resume(pid)

    print(f"Logging Binder calls of {args.package} for {args.seconds}s - use the app now ...\n")
    try:
        time.sleep(args.seconds)
    except KeyboardInterrupt:
        pass
    stopping.set()
    time.sleep(0.3)
    out.close()              # save the log first: detaching can hang
    print(f"\nJava calls: {count['java']}   native transactions: {count['native']}")
    print(f"Saved: {out_path}")
    print(f"Next:  python report.py \"{out_path}\"", flush=True)

    # Removing the hooks can hang if an app thread is blocked inside a hooked call
    # (Binder threads wait inside ioctl). Give it 5 seconds, then just exit.
    t = threading.Thread(target=session.detach, daemon=True)
    t.start()
    t.join(5)
    if t.is_alive():
        print("(detach timed out - the log is complete)", flush=True)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
