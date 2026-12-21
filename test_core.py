"""Uji bagian inti tanpa butuh Roblox atau akun:  py test_core.py"""
import ctypes
import os
import urllib.parse

import roblox
import winapi


def test_dpapi_roundtrip():
    secret = b'{"cookie": "_|WARNING:-DO-NOT-SHARE-THIS"}'
    sealed = winapi.protect(secret)
    assert sealed != secret and secret not in sealed
    assert winapi.unprotect(sealed) == secret


def test_parse_target():
    assert roblox.parse_target("1818")["place"] == "1818"
    t = roblox.parse_target("https://www.roblox.com/games/920587237/Adopt-Me")
    assert t == {"place": "920587237", "job": None, "link_code": None}
    t = roblox.parse_target("https://www.roblox.com/games/1818?privateServerLinkCode=ABC123")
    assert t["link_code"] == "ABC123"
    t = roblox.parse_target("1818 6f9c1a0e-1234-4abc-9def-0123456789ab")
    assert t["job"] == "6f9c1a0e-1234-4abc-9def-0123456789ab"
    for bad in ("", "halo", "https://example.com"):
        try:
            roblox.parse_target(bad)
        except roblox.RobloxError:
            continue
        raise AssertionError(bad)


def test_launch_url():
    url = roblox.launch_url("TICKET", roblox.parse_target("1818"), tracker_id="123")
    assert url.startswith("roblox-player:1+launchmode:play+gameinfo:TICKET+launchtime:")
    launcher = urllib.parse.unquote(url.split("+placelauncherurl:")[1].split("+")[0])
    q = urllib.parse.parse_qs(urllib.parse.urlparse(launcher).query)
    assert q["request"] == ["RequestGame"] and q["placeId"] == ["1818"]
    url = roblox.launch_url("T", roblox.parse_target("https://www.roblox.com/games/1818?privateServerLinkCode=X"), "1")
    assert "RequestPrivateGame" in urllib.parse.unquote(url)


def test_close_named_event_in_own_process():
    name = f"MULTIRBX_TEST_{os.getpid()}_singletonEvent"
    h = winapi.kernel32.CreateEventW(None, False, False, name)
    assert h
    assert winapi.kernel32.OpenEventW(0x00100000, False, name)  # nama ada (handle ke-2)
    closed = winapi.close_named_events([os.getpid()], suffix=name)
    assert closed == 2, closed  # kedua handle bernama itu ditutup
    assert not winapi.kernel32.OpenEventW(0x00100000, False, name)  # nama sudah hilang
    # event lain dengan nama mirip tidak ikut ditutup
    other = winapi.kernel32.CreateEventW(None, False, False, "X" + name)
    assert winapi.close_named_events([os.getpid()], suffix=name) == 0
    winapi.kernel32.CloseHandle(other)


def test_memory_and_trim_on_self():
    pid = os.getpid()
    junk = bytearray(200 * 1024 * 1024)  # 200 MB disentuh -> masuk working set
    for i in range(0, len(junk), 4096):
        junk[i] = 1
    before = winapi.memory_of(pid)[0]
    assert winapi.trim_memory(pid)
    after = winapi.memory_of(pid)[0]
    print(f"    working set Python: {before / 2**20:.0f} MB -> {after / 2**20:.0f} MB")
    assert after < before
    del junk


def test_process_list_and_system():
    assert os.getpid() in winapi.list_pids(os.path.basename(winapi_exe()))
    total, avail, load = winapi.system_memory()
    assert total > avail > 0 and 0 <= load <= 100


def test_low_graphics_xml():
    xml = ('<Item class="UserGameSettings" referent="RBX1"><Properties>\n'
           '<int name="GraphicsQualityLevel">7</int>\n<token name="SavedQualityLevel">0</token>\n'
           '<float name="MasterVolume">0.5</float>\n</Properties></Item>')
    for kind, name, value in roblox.LOW_GRAPHICS:
        xml = roblox._upsert(xml, kind, name, value)
    assert '<int name="GraphicsQualityLevel">1</int>' in xml
    assert '<token name="SavedQualityLevel">1</token>' in xml
    assert '<int name="QualityResetLevel">1</int>' in xml      # yang belum ada ditambahkan
    assert '<float name="MasterVolume">0.5</float>' in xml     # yang lain tidak tersentuh
    assert xml.count("GraphicsQualityLevel") == 1
    xml = roblox._upsert(xml, "int", "FramerateCap", "30")
    assert '<int name="FramerateCap">30</int>' in xml


def test_log_watcher_finds_disconnects():
    import tempfile
    d = tempfile.mkdtemp()
    w = roblox.LogWatcher(d)
    log = os.path.join(d, "0.751_20261221T150000Z_Player_ABCDE_last.log")
    with open(log, "w", encoding="utf-8") as f:
        f.write("Joining game 'x' place 16732694052\n[FLog::GameJoinLoadTime] Report game_join_loadtime: "
                "placeid:16732694052, userid:111\n")
    assert w.poll() == []
    with open(os.path.join(d, "x_Player_Z_CrashHandler_last.log"), "w") as f:
        f.write("userid:999\nLost connection with reason : nope\n")      # diabaikan
    with open(log, "a", encoding="utf-8") as f:
        f.write("[FLog::Network] Client has been disconnected with reason: "
                "You were kicked from this experience: AFK\n")
    got = w.poll()
    assert got == [(111, "You were kicked from this experience: AFK")], got
    assert w.poll() == []                                              # tidak dilaporkan dua kali
    assert not roblox.is_permanent(got[0][1])
    assert roblox.is_permanent("You have been banned")


_CHILD = r"""
import sys, tkinter as tk
root = tk.Tk(); root.title("MultiRBX anti-afk target")
root.bind("<KeyPress>", lambda e: (print(e.keysym, flush=True)))
root.after(100, root.focus_force)
root.after(int(sys.argv[1]), root.destroy)
root.mainloop()
"""


def test_anti_afk_reaches_hidden_window_in_other_process():
    """Seperti Roblox: jendela target milik proses lain, disembunyikan, lalu diberi tombol."""
    import subprocess
    import sys
    import time
    child = subprocess.Popen([sys.executable, "-I", "-c", _CHILD, "6000"],
                             stdout=subprocess.PIPE, text=True)
    try:
        for _ in range(50):
            if winapi.windows_of([child.pid]):
                break
            time.sleep(0.1)
        time.sleep(0.5)
        assert winapi.hide_windows([child.pid])
        result = winapi.anti_afk_tap(child.pid, winapi.AFK_KEYS["Panah Kiri+Kanan (putar kamera)"])
        still_hidden = winapi.hidden_count([child.pid]) >= 1 and not winapi.windows_of([child.pid])
    finally:
        out, _ = child.communicate(timeout=15)
    pressed = out.split()
    print(f"    hasil={result}, tombol diterima proses lain={pressed}, tetap tersembunyi={still_hidden}")
    assert result == "ok", result
    assert pressed == ["Left", "Right"], pressed
    assert still_hidden


def test_hide_and_show_window():
    import tkinter as tk
    root = tk.Tk()
    root.title("MultiRBX test window")
    root.update()
    me = [os.getpid()]
    assert winapi.hide_windows(me)
    root.update()
    assert winapi.hidden_count(me) >= 1 and not winapi.windows_of(me)
    assert winapi.show_windows(me) >= 1
    root.update()
    assert winapi.windows_of(me)
    root.destroy()


def test_ram_cap_holds_and_releases():
    import os
    me = os.getpid()
    junk = bytearray(250 << 20)
    try:
        assert winapi.set_ram_cap(me, 60) and winapi.ram_cap_of(me) == 60
        for i in range(0, len(junk), 4096):
            junk[i] = 1
        ram, commit, _, _ = winapi.process_stats([me])[me]
        ws, _ = winapi.memory_of(me)
        assert ws < 70 << 20, ws            # RAM fisik tertahan di batas
        assert commit > 240 << 20, commit   # tetapi memorinya tetap utuh (dititipkan)
    finally:
        assert winapi.set_ram_cap(me, 0)
    assert winapi.ram_cap_of(me) == 0
    for i in range(0, len(junk), 4096):
        junk[i] = 2
    assert winapi.memory_of(me)[0] > 200 << 20  # setelah dilepas boleh naik lagi


def test_prober_finds_floor():
    import ramcap
    # client simulasi: aman sampai 150 MB, di bawahnya mulai membaca disk
    p, t = ramcap.Prober(300, 0), 0
    while p.result is None and t < 10000:
        t += 3
        cap = p.cap if p.phase in ("settle", "measure") else 0
        hard = 40.0 if 0 < cap < 150 else 1.0
        p.feed(t, hard, 500.0)
    assert p.result == 150, p.result


def test_ramcap_guard_and_bg_only():
    import ramcap

    class FakeApi:
        def __init__(self):
            self.caps, self.hard = {}, 0

        def process_stats(self, pids):
            self.hard += 300  # 100 baca disk/dtk pada tick 3 dtk
            return {p: (50 << 20, 500 << 20, self.hard, self.hard) for p in pids}

        def commit_available(self):
            return 8 << 30

        def set_ram_cap(self, pid, mb):
            self.caps[pid] = mb
            return True

    api = FakeApi()
    rc = ramcap.RamCap(api)
    msgs = []
    for i in range(12):
        msgs += rc.tick([1, 2], hidden={1}, cap_mb=100, bg_only=True, now=i * 3)
    assert api.caps.get(2, 0) == 0                 # jendela terlihat tidak dikunci
    assert api.caps[1] == 150, api.caps     # dilonggarkan 50 MB oleh pengaman
    assert any("dilonggarkan" in m for m in msgs if isinstance(m, str))
    rc.release_all()
    assert api.caps[1] == 0


def winapi_exe():
    buf = ctypes.create_unicode_buffer(32768)
    winapi.kernel32.GetModuleFileNameW(None, buf, 32768)
    return buf.value


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("OK  ", name)
            except Exception as e:
                failed += 1
                print("FAIL", name, repr(e))
    print("Semua lulus." if not failed else f"{failed} gagal.")
    raise SystemExit(1 if failed else 0)
