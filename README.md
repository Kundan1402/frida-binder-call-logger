# Frida Binder Call Logger

Android apps talk to system services (location, Wi-Fi, clipboard...) through **Binder**. This tool uses **Frida** to log every
Binder call an app makes, turns method numbers into names, and lists the services the app reaches: its Binder **attack surface**.

## How it works

| Step | File | What it does |
|---|---|---|
| 1. Hook | `binder_logger.js` | **Java level:** `BinderProxy.transact(code, data, reply, flags)` gives service name, method code, data size, and the app line that made the call. **Native level:** `ioctl(BINDER_WRITE_READ)` in libc also catches calls from C/C++ code |
| 2. Save | `logger.py` | Starts the app with the script and writes one JSON line per call to `logs/` |
| 3. Name the codes | `aidl_map.py` | Reads `TRANSACTION_xxx = N` from the jadx output of the phone's framework and makes `aidl_map.json` |
| 4. Report | `report.py` | Groups calls by service and method into a Markdown report |

Names are found in two ways: at runtime (the script reads the same constants inside the app) and offline (the jadx table).

## Results (InsecureNotes test app, Android 11 emulator, 40 seconds)

- **182** Java-level calls to **28** services and **73** methods, and **490** native-level transactions (these include the Java ones).
- Tapping the app's button makes 4 service calls, and all 4 were logged in the order of the source code:

| Service | Method | Code | Data |
|---|---|---|---|
| `ILocationManager` | `getAllProviders` | 29 | 84 B |
| `IPackageManager` | `getPackageInfo` | 3 | 152 B |
| `IWifiManager` | `getWifiEnabledState` | 31 | 76 B |
| `IClipboard` | `hasPrimaryClip` | 5 | 132 B |

- **Check:** for 165 calls both methods gave a name, and all 165 agreed. The other 17 calls have no name because their
  interfaces are not AIDL (`IContentProvider`) or belong to Google or Chromium code outside the framework.
- `aidl_map.json`: 791 interfaces, 7,540 methods.

Full report: `logs/*.md`. Note: the accessibility calls in it come from `uiautomator`, which the demo uses to find the button.

## Problems I hit, and the fixes

1. **Recursion:** asking a Binder object for its name is itself a Binder call, so the hook would call itself. Fix: a guard flag.
2. **Lost calls:** one guard shared by all threads drops calls other threads make at that moment. Fix: one guard per thread.
3. **Wi-Fi was missing from the name table:** Android 11 keeps it in a separate module (`framework-wifi.jar`), not `framework.jar`.
4. **The logger hung when disconnecting.** Likely cause: Binder threads wait inside the hooked `ioctl`. Fix: save the log first,
   then disconnect with a 5-second limit.

## Limits

- It logs the **size** of the data, not the contents.
- Method codes change between Android versions, so build the table from the same phone you log.
- It needs root or an emulator for `frida-server` (without root: `frida-gadget` inside the APK).
- It does not find bugs by itself. It shows where to look. Next step: send changed data to one of these methods (fuzzing).

## Setup

- `pip install -r requirements.txt` (Frida **16.7.19**)
- An Android 11 x86_64 emulator with a `google_apis` image, so `adb root` works
- `frida-server-16.7.19-android-x86_64.xz` from the [Frida releases](https://github.com/frida/frida/releases/tag/16.7.19),
  unpacked into this folder as `frida-server-16.7.19-x86_64`
- The InsecureNotes test app, installed on the emulator. It is in my
  [apk-security-analyzer](https://github.com/Kundan1402/apk-security-analyzer) repository (`test-app/InsecureNotes.apk`)

`aidl_map.json` in this repository is for that Android 11 image. `aidl_map.py` explains how to make one for another phone.

## Run it

```powershell
powershell -ExecutionPolicy Bypass -File run_demo.ps1
python report.py logs\<file>.jsonl --aidl-map aidl_map.json
```

Log another app while you use it by hand (`frida-server` must be running):
```powershell
python logger.py com.android.settings --seconds 60
```
