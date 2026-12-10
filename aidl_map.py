#!/usr/bin/env python3
"""
aidl_map.py - build a "method code -> method name" table from jadx output.

AIDL generates, for every interface, a Stub class like:

    public static abstract class Stub extends Binder implements ILocationManager {
        private static final String DESCRIPTOR = "android.location.ILocationManager";
        static final int TRANSACTION_getAllProviders = 12;
        ...

Steps:
    adb pull /system/framework/framework.jar
    ..\\tools\\jadx.cmd -d jadx_framework framework.jar
    python aidl_map.py jadx_framework          -> aidl_map.json

Some services are not in framework.jar. On Android 11, Wi-Fi is in
/apex/com.android.wifi/javalib/framework-wifi.jar. Pull and decompile those
into the same parent folder, and pass that folder to this script.
(Full list of jars: adb shell, then: echo $BOOTCLASSPATH)

Codes change between Android versions: build the map from the phone you log.

(also works on an app's own jadx output, to map the app's own AIDL services)
"""
import json
import re
import sys
from pathlib import Path

DESC_RX = re.compile(r'DESCRIPTOR\s*=\s*"([\w.$]+)"')
TXN_RX = re.compile(r'TRANSACTION_(\w+)\s*=\s*(?:(\d+)|IBinder\.FIRST_CALL_TRANSACTION\s*\+\s*(\d+))')
FIRST_CALL_TRANSACTION = 1


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    table = {}
    for f in root.rglob("*.java"):
        text = f.read_text(encoding="utf-8", errors="replace")
        if "TRANSACTION_" not in text:
            continue
        desc = DESC_RX.search(text)
        if not desc:
            continue
        methods = {}
        for name, num, plus in TXN_RX.findall(text):
            code = int(num) if num else FIRST_CALL_TRANSACTION + int(plus)
            methods[str(code)] = name
        if methods:
            table.setdefault(desc.group(1), {}).update(methods)
    out = Path("aidl_map.json")
    out.write_text(json.dumps(table, indent=1, sort_keys=True))
    print(f"{len(table)} interfaces, {sum(len(v) for v in table.values())} methods -> {out}")


if __name__ == "__main__":
    main()
