/*
 * binder_logger.js - log every Binder call an Android app makes.
 *
 * Two hook points:
 *   1. Java  : android.os.BinderProxy.transact(code, data, reply, flags)
 *              -> every Binder call made from Java code (most framework APIs).
 *              We read the interface name and turn the method code into a
 *              method name using the AIDL Stub's TRANSACTION_* constants.
 *   2. Native: ioctl(fd, BINDER_WRITE_READ, ...) in libc
 *              -> the lowest level, catches calls from C/C++ code too.
 *              We parse binder_write_read -> BC_TRANSACTION -> binder_transaction_data.
 *
 * Each call is sent to the Python host (logger.py) as a JSON message.
 */
'use strict';

const CONFIG = {
    javaHook: true,
    nativeHook: true,     // ioctl level; set false if it is too noisy
    javaStack: true,      // record which app method caused the call
};

// ------------------------------------------------------------------ Java layer
function hookJava() {
    Java.perform(function () {
        const BinderProxy = Java.use('android.os.BinderProxy');
        const Thread = Java.use('java.lang.Thread');
        const nameCache = {};          // descriptor -> {code: methodName}
        const busy = {};               // re-entry guard, one per thread (see note below)

        // Map method code -> method name using AIDL generated constants:
        //   class ILocationManager$Stub { static final int TRANSACTION_getAllProviders = 12; }
        function methodName(descriptor, code) {
            if (!(descriptor in nameCache)) {
                const map = {};
                try {
                    const stub = Java.use(descriptor + '$Stub');
                    const fields = stub.class.getDeclaredFields();
                    for (let i = 0; i < fields.length; i++) {
                        const f = fields[i];
                        const n = f.getName();
                        if (n.indexOf('TRANSACTION_') === 0) {
                            f.setAccessible(true);
                            map[f.getInt(null)] = n.substring('TRANSACTION_'.length);
                        }
                    }
                } catch (e) { /* hidden / non-AIDL interface: leave map empty */ }
                nameCache[descriptor] = map;
            }
            return nameCache[descriptor][code] || null;
        }

        function callerFrame() {
            // first stack frame that is not framework code = the app code that made the call
            const st = Thread.currentThread().getStackTrace();
            for (let i = 0; i < st.length; i++) {
                const c = st[i].getClassName();
                if (!/^(android\.|java\.|dalvik\.|com\.android\.internal\.|androidx\.|libcore\.)/.test(c))
                    return c + '.' + st[i].getMethodName() + ':' + st[i].getLineNumber();
            }
            return st.length > 6 ? st[6].toString() : '';
        }

        BinderProxy.transact.implementation = function (code, data, reply, flags) {
            // NOTE: getInterfaceDescriptor() is itself a Binder call. Without this
            // guard our hook would hook its own call -> endless recursion.
            // It must be per thread: one shared flag would silently drop calls that
            // other threads make while this one is being logged.
            const tid = Process.getCurrentThreadId();
            if (!busy[tid]) {
                busy[tid] = true;
                try {
                    let desc = '?';
                    try { desc = this.getInterfaceDescriptor(); } catch (e) {}
                    send({
                        layer: 'java',
                        service: desc,
                        code: code,
                        method: methodName(desc, code),
                        size: data.dataSize(),
                        oneway: (flags & 1) === 1,     // FLAG_ONEWAY = async call
                        caller: CONFIG.javaStack ? callerFrame() : '',
                        tid: tid,
                        ts: Date.now(),
                    });
                } catch (e) {
                    send({ layer: 'error', msg: String(e) });
                }
                delete busy[tid];
            }
            return this.transact(code, data, reply, flags);
        };
        send({ layer: 'info', msg: 'Java hook on BinderProxy.transact installed' });
    });
}

// ---------------------------------------------------------------- native layer
// Kernel structs (64-bit):
//   struct binder_write_read { u64 write_size, write_consumed, write_buffer, read_size, read_consumed, read_buffer; }
//   write_buffer = list of [u32 command][payload]...
//   BC_TRANSACTION / BC_REPLY payload = struct binder_transaction_data (64 bytes):
//     +0  target.handle (u32 / ptr 8)   +8 cookie (8)   +16 code (u32)   +20 flags (u32)
//     +24 sender_pid  +28 sender_euid  +32 data_size (u64)  +40 offsets_size (u64)  +48 data ptrs (16)
const BINDER_WRITE_READ = 0xc0306201;      // _IOWR('b', 1, struct binder_write_read) on 64-bit
const BC_TRANSACTION     = 0x40406300;     // _IOW('c', 0, struct binder_transaction_data)
const BC_TRANSACTION_SG  = 0x40486311;
const INTERFACE_TRANSACTION = 0x5f4e5446;  // '_NTF' = "what is your interface name?" (our own lookups)

function hookNative() {
    if (Process.pointerSize !== 8) {
        send({ layer: 'info', msg: 'native hook only written for 64-bit, skipped' });
        return;
    }
    const ioctl = Module.findExportByName('libc.so', 'ioctl');
    Interceptor.attach(ioctl, {
        onEnter(args) {
            if ((args[1].toUInt32() >>> 0) !== BINDER_WRITE_READ) return;
            const bwr = args[2];
            const writeSize = bwr.readU64().toNumber();
            if (writeSize === 0) return;
            let p = bwr.add(16).readPointer();          // write_buffer
            const end = p.add(writeSize);
            while (p.compare(end) < 0) {
                const cmd = p.readU32() >>> 0;
                p = p.add(4);
                const payload = (cmd >>> 16) & 0x3fff;   // _IOC_SIZE(cmd)
                if ((cmd === BC_TRANSACTION || cmd === BC_TRANSACTION_SG) &&
                        p.add(16).readU32() !== INTERFACE_TRANSACTION) {
                    send({
                        layer: 'native',
                        handle: p.readU32(),
                        code: p.add(16).readU32(),
                        oneway: (p.add(20).readU32() & 1) === 1,
                        size: p.add(32).readU64().toNumber(),
                        tid: Process.getCurrentThreadId(),
                        ts: Date.now(),
                    });
                }
                p = p.add(payload);
            }
        }
    });
    send({ layer: 'info', msg: 'native hook on ioctl(BINDER_WRITE_READ) installed' });
}

if (CONFIG.javaHook && Java.available) hookJava();
if (CONFIG.nativeHook) hookNative();
