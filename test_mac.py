"""Tes khusus macOS dengan Roblox tiruan (tanpa akun):  python3 test_mac.py

Butuh Xcode Command Line Tools (clang). Tidak menyentuh Roblox atau data MultiRBX asli."""
import os
import shutil
import subprocess
import ctypes
import tempfile
import threading
import time
import traceback

import macapi
import roblox

FAKE = r"""
#import <Cocoa/Cocoa.h>
#include <semaphore.h>
#include <fcntl.h>
static void note(NSString *s) {
    NSString *p = [NSString stringWithFormat:@"%s/fake.txt", getenv("HOME")];
    FILE *f = fopen(p.UTF8String, "a"); fprintf(f, "%s\n", s.UTF8String); fclose(f);
}
int main(int argc, char **argv) { @autoreleasepool {
    // tiru aturan 'satu client saja': nama semaphore yang masih ada = keluar
    if (sem_open("/robloxPlayerStartedEvent", O_CREAT | O_EXCL, 0600, 0) == SEM_FAILED) return 7;
    for (int i = 1; i < argc; i++) note([NSString stringWithFormat:@"arg %s", argv[i]]);
    NSApplication *app = [NSApplication sharedApplication];
    [app setActivationPolicy:NSApplicationActivationPolicyRegular];
    NSWindow *w = [[NSWindow alloc] initWithContentRect:NSMakeRect(100, 100, 300, 200)
        styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
    [w makeKeyAndOrderFront:nil];
    [NSEvent addLocalMonitorForEventsMatchingMask:NSEventMaskKeyDown handler:^NSEvent *(NSEvent *e) {
        note([NSString stringWithFormat:@"key %d", e.keyCode]); return nil; }];
    [app run];
} return 0; }
"""
PLIST = """<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.multirbx.faketest</string>
<key>CFBundleExecutable</key><string>RobloxPlayer</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMultipleInstancesProhibited</key><true/></dict></plist>"""

TMP = tempfile.mkdtemp(prefix="multirbx-test-")


_run_loop = macapi._sig(macapi.CF, "CFRunLoopRunInMode", ctypes.c_int32, ctypes.c_void_p,
                        ctypes.c_double, ctypes.c_bool)
_mode = ctypes.c_void_p.in_dll(macapi.CF, "kCFRunLoopDefaultMode")


def pump(seconds=0.1):
    """Jalankan run loop sebentar, seperti yang dilakukan tkinter di aplikasi asli.
    Tanpa ini status aplikasi lain (tersembunyi, di depan) tidak diperbarui."""
    end = time.time() + seconds
    while time.time() < end:
        _run_loop(_mode, 0.02, False)
        time.sleep(0.01)


def wait(cond, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        pump()
    return False


def in_background(fn, *args):
    """Seperti di app.py: kerja di thread lain sementara thread utama melayani run loop."""
    out = []
    t = threading.Thread(target=lambda: out.append(fn(*args)), daemon=True)
    t.start()
    wait(lambda: not t.is_alive(), 20)
    return out[0] if out else None


def notes(uid):
    try:
        with open(os.path.join(macapi.profile_dir(uid), "fake.txt"), encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def test_keychain():
    service = b"MultiRBX-test"
    macapi.delete_secret(service)
    assert macapi.load_secret(service) is None
    macapi.save_secret(b"rahasia-1", service)
    assert macapi.load_secret(service) == b"rahasia-1"
    big = b"x" * 20000                      # banyak akun = data panjang
    macapi.save_secret(big, service)
    assert macapi.load_secret(service) == big
    macapi.delete_secret(service)
    assert macapi.load_secret(service) is None


def test_system_and_stats():
    total, avail, load = macapi.system_memory()
    assert total > avail > 0 and 0 <= load <= 100
    ram, footprint, _, _ = macapi.process_stats([os.getpid()])[os.getpid()]
    assert 1 << 20 < ram < 4 << 30 and 1 << 20 < footprint < 4 << 30
    assert macapi.idle_seconds() >= 0


def test_https_certificates():
    try:
        roblox.account_info("cookie-palsu")
    except roblox.RobloxError as e:
        assert "Tidak bisa terhubung" not in str(e), e


def test_log_dirs_cover_profiles():
    d = os.path.join(macapi.profile_dir(42), "Library", "Logs", "Roblox")
    os.makedirs(d, exist_ok=True)
    w = roblox.LogWatcher()
    with open(os.path.join(d, "0.7_Player_X_last.log"), "w", encoding="utf-8") as f:
        f.write("userid:42\nLost connection with reason : tes\n")
    assert (42, "tes") in w.poll()


def test_two_clients():
    app = os.path.join(TMP, "Roblox.app", "Contents")
    os.makedirs(os.path.join(app, "MacOS"))
    with open(os.path.join(app, "Info.plist"), "w") as f:
        f.write(PLIST)
    src = os.path.join(TMP, "fake.m")
    with open(src, "w") as f:
        f.write(FAKE)
    subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa", src, "-o",
                    os.path.join(app, "MacOS", "RobloxPlayer")], check=True)
    settings = os.path.join(TMP, "GlobalBasicSettings_13.xml")
    with open(settings, "w") as f:
        f.write("<x/>")
    macapi.APP_PATHS[:] = [os.path.join(TMP, "Roblox.app")]
    a = macapi.start_client("roblox-player:satu", 1, settings)
    b = None
    try:
        assert wait(lambda: macapi.windows_of([a])), "client pertama tidak terbuka"
        b = macapi.start_client("roblox-player:dua", 2, settings)
        assert wait(lambda: macapi.windows_of([b])), "client kedua tidak terbuka"
        assert {a, b} <= set(macapi.list_pids()), (a, b, macapi.list_pids())
        assert "arg roblox-player:satu" in notes(1) and "arg roblox-player:dua" in notes(2), (notes(1), notes(2))
        assert os.path.isfile(os.path.join(macapi.profile_dir(1), "Library", "Roblox",
                                           "GlobalBasicSettings_13.xml"))
        assert macapi.set_priority(a, 10) and os.getpriority(os.PRIO_PROCESS, a) == 10
        hidden = macapi.hide_windows([a])
        assert hidden == [a], hidden
        assert wait(lambda: macapi.hidden_count([a]) == 1), f"tidak tersembunyi (izin Accessibility: {macapi.can_send_keys()})"
        assert macapi.hidden_count([b]) == 0
        if macapi.can_send_keys():
            result = in_background(macapi.anti_afk_tap, a, [macapi.KEY_LEFT, macapi.KEY_RIGHT])
            print("    anti-AFK:", result, [n for n in notes(1) if n.startswith("key")])
            front = macapi.foreground_window()
            assert result == "ok", (result, a, b, front, front and macapi._path_of(front),
                                    in_background(macapi._activate, a, 5))
            assert wait(lambda: "key 123" in notes(1) and "key 124" in notes(1), 3)
            assert not any(n.startswith("key") for n in notes(2))
            assert wait(lambda: macapi.hidden_count([a]) == 1), "tidak disembunyikan lagi"
        else:
            print("    anti-AFK dilewati: belum ada izin Accessibility")
            assert macapi.anti_afk_tap(a, [macapi.KEY_SPACE]) == "blocked"
        assert macapi.show_windows([a]) == 1
        assert wait(lambda: macapi.hidden_count([a]) == 0), "tidak tampil lagi"
    finally:
        for p in (a, b):
            if p:
                macapi.terminate(p)
    assert wait(lambda: not {a, b} & set(macapi.list_pids())), "client tidak tertutup"


def test_gui():
    import app
    roblox.APP_DIR = TMP
    roblox.SETTINGS_FILE = os.path.join(TMP, "settings.json")
    roblox.SESSIONS_FILE = os.path.join(TMP, "sessions.json")
    roblox.load_accounts = lambda: []
    app.App._ask_key_permission = lambda self: None
    w = app.App()
    end = time.time() + 5
    while time.time() < end:
        w.update()
        time.sleep(0.02)
    assert "RAM" in w.sys_var.get()
    w.destroy()


if __name__ == "__main__":
    macapi.PROFILES_DIR = os.path.join(TMP, "Profiles")
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("OK  ", name, flush=True)
            except Exception as e:
                failed += 1
                print("FAIL", name, repr(e), flush=True)
                print(traceback.format_exc(), flush=True)
    shutil.rmtree(TMP, ignore_errors=True)
    print("Semua lulus." if not failed else f"{failed} gagal.")
    raise SystemExit(1 if failed else 0)
