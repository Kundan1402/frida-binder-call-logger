#!/usr/bin/env python3
"""
report.py - turn a Binder log into an "attack surface" report.

    python report.py logs/<package>_<time>.jsonl [--aidl-map aidl_map.json]

For every system service the app talked to, lists the methods called,
how many times, the data sizes, and which app code made the call.
Optional --aidl-map (made by aidl_map.py from jadx output) fills in method
names that the runtime lookup could not resolve.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log", type=Path)
    ap.add_argument("--aidl-map", type=Path)
    args = ap.parse_args()

    aidl = json.loads(args.aidl_map.read_text()) if args.aidl_map else {}
    calls = [json.loads(l) for l in args.log.read_text(encoding="utf-8").splitlines() if l.strip()]
    java = [c for c in calls if c["layer"] == "java"]
    native = [c for c in calls if c["layer"] == "native"]

    svc = defaultdict(lambda: defaultdict(lambda: {"n": 0, "sizes": [], "callers": set(), "oneway": False}))
    for c in java:
        name = c.get("method") or aidl.get(c["service"], {}).get(str(c["code"])) or f"code_{c['code']}"
        m = svc[c["service"]][(c["code"], name)]
        m["n"] += 1
        m["sizes"].append(c["size"])
        m["oneway"] |= c["oneway"]
        if c.get("caller"):
            m["callers"].add(c["caller"])

    lines = [f"# Binder attack surface - {args.log.stem}", "",
             f"- Java-level Binder calls: **{len(java)}**",
             f"- Native-level BC_TRANSACTIONs: **{len(native)}**",
             f"- Distinct services: **{len(svc)}**, distinct methods: **{sum(len(v) for v in svc.values())}**", "",
             "Most of these services run in more privileged processes, mainly system_server. Not all do:",
             "callbacks and Chromium's own child process are also in the list, so check each one.",
             "Every method is an entry point (its onTransact case) that receives data the app controls.", ""]
    for s in sorted(svc, key=lambda k: -sum(m["n"] for m in svc[k].values())):
        lines += [f"## {s}", "", "| code | method | calls | data size (min-max B) | oneway | called from |",
                  "|---:|---|---:|---|:---:|---|"]
        for (code, name), m in sorted(svc[s].items()):
            callers = "<br>".join(sorted(m["callers"])[:3])
            lines.append(f"| {code} | `{name}` | {m['n']} | {min(m['sizes'])}-{max(m['sizes'])} | "
                         f"{'yes' if m['oneway'] else ''} | {callers} |")
        lines.append("")

    out = args.log.with_suffix(".md")
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:8]))
    print(f"\nReport: {out}")


if __name__ == "__main__":
    main()
