"""Lapisan macOS untuk MultiRBX. Nama fungsinya sama dengan winapi.py.

Hanya memakai pustaka standar Python (ctypes). Aplikasi Roblox tidak disalin,
diubah, atau disuntik: yang dijalankan adalah Roblox.app asli.

Cara menjalankan banyak client (binary langsung, semaphore dilepas, HOME terpisah
per akun) mengikuti proyek berlisensi MIT:
https://github.com/decypted/roblox-macos-multi-instance
"""
import ctypes
import os
import shutil
import signal
import subprocess
import threading
import time

HAS_RAM_CONTROL = False   # macOS tidak punya cara resmi membatasi RAM fisik aplikasi lain
AFK_BLOCKED_HINT = ("izinkan Terminal/Python di System Settings > Privacy & Security > "
                    "Accessibility, dan jangan kunci layar")
STORAGE_NOTE = "Data akun disimpan di Keychain macOS milik user ini."

HOME = os.path.expanduser("~")
DATA_DIR = os.path.join(HOME, "Library", "Application Support", "MultiRBX")
PROFILES_DIR = os.path.join(DATA_DIR, "Profiles")
ROBLOX_DIR = os.path.join(HOME, "Library", "Roblox")
LOG_DIR = os.path.join(HOME, "Library", "Logs", "Roblox")
ROBLOX_EXE = "RobloxPlayer"
APP_PATHS = ["/Applications/Roblox.app", os.path.join(HOME, "Applications", "Roblox.app")]

PRIORITY = {"Normal": 0, "Di bawah normal": 10, "Rendah (Idle)": 20}


def _framework(name):
    return ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")


libc = ctypes.CDLL(None, use_errno=True)
CF = _framework("CoreFoundation")
CG = _framework("CoreGraphics")
AS = _framework("ApplicationServices")
SEC = _framework("Security")
_framework("AppKit")
objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")

_p, _i32, _u32, _bool = ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32, ctypes.c_bool


def _sig(lib, name, restype, *argtypes):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = restype, list(argtypes)
    return fn


# ---- Objective-C -------------------------------------------------------------
_get_class = _sig(objc, "objc_getClass", _p, ctypes.c_char_p)
_sel = _sig(objc, "sel_registerName", _p, ctypes.c_char_p)
_pool_push = _sig(objc, "objc_autoreleasePoolPush", _p)
_pool_pop = _sig(objc, "objc_autoreleasePoolPop", None, _p)
_msg_addr = ctypes.cast(objc.objc_msgSend, _p).value


def _msg(obj, selector, restype=_p, argtypes=(), *args):
    """Panggil method Objective-C. Tipe harus persis, terutama di Apple Silicon."""
    if not obj:
        return None
    fn = ctypes.CFUNCTYPE(restype, _p, _p, *argtypes)(_msg_addr)
    return fn(obj, _sel(selector.encode()), *args)


class _Pool:
    def __enter__(self):
        self.pool = _pool_push()

    def __exit__(self, *_):
        _pool_pop(self.pool)


def _running_app(pid):
    """NSRunningApplication untuk pid (atau None). Panggil di dalam _Pool."""
    return _msg(_get_class(b"NSRunningApplication"), "runningApplicationWithProcessIdentifier:",
                _p, (_i32,), pid)


# ---- proses ------------------------------------------------------------------
_listallpids = _sig(libc, "proc_listallpids", ctypes.c_int, _p, ctypes.c_int)
_pidpath = _sig(libc, "proc_pidpath", ctypes.c_int, ctypes.c_int, _p, _u32)
_rusage = _sig(libc, "proc_pid_rusage", ctypes.c_int, ctypes.c_int, ctypes.c_int, _p)
_children = set()    # pid yang kita jalankan dan belum keluar


def _path_of(pid):
    buf = ctypes.create_string_buffer(4096)
    n = _pidpath(pid, buf, 4096)
    return buf.raw[:n].decode("utf-8", "replace") if n > 0 else ""


def list_pids(exe_name=ROBLOX_EXE):
    """PID semua client Roblox (tanpa pembantu menu bar yang tidak punya jendela)."""
    count = _listallpids(None, 0)
    if count <= 0:
        return []
    arr = (ctypes.c_int * (count + 256))()
    count = _listallpids(arr, ctypes.sizeof(arr))
    out = []
    with _Pool():
        for pid in sorted(arr[:max(0, count)]):
            if pid <= 0 or os.path.basename(_path_of(pid)) != exe_name:
                continue
            if exe_name == ROBLOX_EXE and pid not in _children:
                app = _running_app(pid)
                if app and _msg(app, "activationPolicy", ctypes.c_long) != 0:
                    continue
            out.append(pid)
    return out


class _RUSAGE_V0(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in (
        "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins", "wired_size",
        "resident_size", "phys_footprint", "proc_start_abstime", "proc_exit_abstime")]


def process_stats(pids):
    """{pid: (ram_fisik, jejak_memori, pageins, pageins)}.

    Jejak memori = kolom 'Memory' di Activity Monitor (termasuk yang dikompres)."""
    out = {}
    for pid in pids:
        r = _RUSAGE_V0()
        if _rusage(pid, 0, ctypes.byref(r)) == 0:
            out[pid] = (r.resident_size, r.phys_footprint, r.pageins, r.pageins)
    return out


def memory_of(pid):
    s = process_stats([pid]).get(pid)
    return s[:2] if s else None


def system_memory():
    """(total_bytes, available_bytes, load_percent)."""
    total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    try:
        text = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        text = ""
    pages = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        value = value.strip().rstrip(".")
        if value.isdigit():
            pages[key.strip()] = int(value)
    free = sum(pages.get(k, 0) for k in ("Pages free", "Pages inactive", "Pages speculative"))
    avail = min(total, free * os.sysconf("SC_PAGE_SIZE"))
    return total, avail, round(100 * (total - avail) / total)


def _alive(pid):
    return os.path.basename(_path_of(pid)) == ROBLOX_EXE


def terminate(pid):
    """Tutup dengan sopan; paksa jika belum keluar setelah 5 detik."""
    if not _alive(pid):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False

    def force():
        if _alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    t = threading.Timer(5, force)
    t.daemon = True
    t.start()
    return True


def set_priority(pid, nice):
    """Turunkan prioritas CPU. macOS tidak mengizinkan menaikkannya lagi tanpa admin,
    jadi 'Normal' baru berlaku untuk client yang dibuka berikutnya."""
    try:
        if os.getpriority(os.PRIO_PROCESS, pid) < nice:
            os.setpriority(os.PRIO_PROCESS, pid, nice)
        return True
    except OSError:
        return False


# Tidak ada padanannya di macOS; ramcap.py tetap bisa memakai modul ini.
def trim_memory(pid):
    return False


def set_ram_cap(pid, mb):
    return False


def commit_available():
    return 1 << 62


# ---- jendela -----------------------------------------------------------------
def windows_of(pids, visible_only=True):
    """Client yang sudah selesai dibuka (dan tidak disembunyikan)."""
    out = []
    with _Pool():
        for pid in pids:
            app = _running_app(pid)
            if app and _msg(app, "isFinishedLaunching", _bool):
                if not visible_only or not _msg(app, "isHidden", _bool):
                    out.append((pid, pid))
    return out


def _set_ax(pid, attribute, value):
    """Ubah atribut aplikasi lewat Accessibility (hanya berhasil jika sudah diizinkan)."""
    element = _ax_app(pid)
    if not element:
        return False
    name = _cfstring(None, attribute, 0x08000100)   # UTF-8
    try:
        return _ax_set(element, name, _cf_true if value else _cf_false) == 0
    finally:
        _release(name)
        _release(element)


def _set_hidden(pid, hidden):
    """hide/unhide bisa menjawab 'tidak' walaupun permintaannya diterima, jadi jawabannya
    tidak dipakai; keadaan sebenarnya dibaca dari isHidden (lihat hidden_count)."""
    with _Pool():
        _msg(_running_app(pid), "hide" if hidden else "unhide", _bool)
    _set_ax(pid, b"AXHidden", hidden)


def hide_windows(pids):
    """Minta client disembunyikan (sama seperti Cmd+H)."""
    done = [pid for pid, _ in windows_of(pids)]
    for pid in done:
        _set_hidden(pid, True)
    return done


minimize_windows = hide_windows


def hidden_count(pids):
    with _Pool():
        return sum(1 for pid, _ in windows_of(pids, visible_only=False)
                   if _msg(_running_app(pid), "isHidden", _bool))


def show_windows(pids):
    n = 0
    for pid, _ in windows_of(pids, visible_only=False):
        if hidden_count([pid]):
            _set_hidden(pid, False)
            n += 1
    return n


def set_window_title(pid, title):
    """macOS tidak mengizinkan mengganti judul jendela aplikasi lain."""


def main_window(pid):
    wins = windows_of([pid], visible_only=False)
    return wins[0][0] if wins else None


def foreground_window():
    """PID aplikasi yang sedang di depan."""
    with _Pool():
        ws = _msg(_get_class(b"NSWorkspace"), "sharedWorkspace")
        app = _msg(ws, "frontmostApplication")
        return _msg(app, "processIdentifier", _i32) if app else None


# ---- anti-AFK ------------------------------------------------------------------
KEY_LEFT, KEY_RIGHT, KEY_SPACE = 123, 124, 49
AFK_KEYS = {
    "Panah Kiri+Kanan (putar kamera)": [KEY_LEFT, KEY_RIGHT],
    "Spasi (lompat)": [KEY_SPACE],
}
_new_key = _sig(CG, "CGEventCreateKeyboardEvent", _p, _p, ctypes.c_uint16, _bool)
_post = _sig(CG, "CGEventPost", None, _u32, _p)
_idle = _sig(CG, "CGEventSourceSecondsSinceLastEventType", ctypes.c_double, _i32, _u32)
_trusted = _sig(AS, "AXIsProcessTrusted", ctypes.c_ubyte)
_ax_app = _sig(AS, "AXUIElementCreateApplication", _p, _i32)
_ax_set = _sig(AS, "AXUIElementSetAttributeValue", _i32, _p, _p, _p)
_release = _sig(CF, "CFRelease", None, _p)
_cfstring = _sig(CF, "CFStringCreateWithCString", _p, _p, ctypes.c_char_p, _u32)
_cf_true = _p.in_dll(CF, "kCFBooleanTrue")
_cf_false = _p.in_dll(CF, "kCFBooleanFalse")


def idle_seconds():
    return _idle(1, 0xFFFFFFFF)   # kCGEventSourceStateHIDSystemState, semua jenis input


def can_send_keys():
    return bool(_trusted())


def request_key_permission():
    """Minta izin Accessibility (dialog macOS muncul sekali) dan buka halamannya."""
    if can_send_keys():
        return True
    try:
        _sig(CG, "CGRequestPostEventAccess", _bool)()
    except AttributeError:
        pass
    subprocess.Popen(["/usr/bin/open", "x-apple.systempreferences:com.apple.preference.security"
                                       "?Privacy_Accessibility"])
    return False


def _key(code, down):
    ev = _new_key(None, code, down)
    if not ev:
        return False
    _post(0, ev)   # kCGHIDEventTap
    _release(ev)
    return True


def _activate(pid, timeout=1.5):
    """Bawa aplikasi ke depan. macOS 14+ bisa mengabaikan activate biasa, jadi
    permintaan yang sama juga dikirim lewat Accessibility."""
    with _Pool():
        _msg(_running_app(pid), "activateWithOptions:", _bool, (ctypes.c_ulong,), 3)
    _set_ax(pid, b"AXFrontmost", True)
    end = time.time() + timeout
    while time.time() < end:
        if foreground_window() == pid:
            return True
        time.sleep(0.05)
    return False


def anti_afk_tap(pid, keys, hold=0.08):
    """Kirim ketukan tombol ke client, lalu kembalikan keadaan semula.

    Jendelanya terlihat sekejap: macOS tidak punya cara menyembunyikannya
    sambil tetap menerima input. Mengembalikan 'ok', 'no-window', atau 'blocked'."""
    if not main_window(pid):
        return "no-window"
    if not can_send_keys():
        return "blocked"
    prev = foreground_window()
    was_hidden = bool(hidden_count([pid]))
    ok = True
    try:
        if was_hidden:
            show_windows([pid])
        if not _activate(pid):
            return "blocked"     # jangan pernah mengetik ke aplikasi lain
        time.sleep(0.2)
        for code in keys:
            if foreground_window() != pid:
                return "blocked"
            down = _key(code, True)
            time.sleep(hold)
            ok = _key(code, False) and down and ok
            time.sleep(0.15)
    finally:
        if was_hidden:
            _set_hidden(pid, True)
        if prev and prev != pid:
            _activate(prev, timeout=0.5)
    return "ok" if ok else "blocked"


# ---- multi-instance & peluncuran ----------------------------------------------
_sem_unlink = _sig(libc, "sem_unlink", ctypes.c_int, ctypes.c_char_p)
SEMAPHORES = (b"/robloxPlayerStartedEvent", b"/RobloxPlayerUniq")   # build baru, build lama


def hold_singleton_mutex():
    return True


def prepare_multi_instance():
    """Lepas nama semaphore 'satu client saja'. Client yang sedang jalan tidak terganggu."""
    return sum(_sem_unlink(name) == 0 for name in SEMAPHORES)


def roblox_app():
    return next((p for p in APP_PATHS if os.path.isdir(p)), None)


def profile_dir(uid):
    return os.path.join(PROFILES_DIR, str(int(uid)))


def log_dirs():
    """Folder log bersama + folder log setiap profil akun."""
    out = [LOG_DIR]
    try:
        out += [os.path.join(PROFILES_DIR, n, "Library", "Logs", "Roblox")
                for n in os.listdir(PROFILES_DIR)]
    except OSError:
        pass
    return out


def _prepare_profile(uid, settings_file):
    """Tiap akun punya folder HOME sendiri, jadi login tidak saling menimpa."""
    home = profile_dir(uid)
    os.makedirs(home, exist_ok=True)
    os.chmod(home, 0o700)     # berisi cookie login Roblox
    if os.path.isfile(settings_file):   # grafis/FPS dari pengaturan bersama
        dest = os.path.join(home, "Library", "Roblox")
        os.makedirs(dest, exist_ok=True)
        shutil.copyfile(settings_file, os.path.join(dest, os.path.basename(settings_file)))
    return home


_attr_p = ctypes.POINTER(_p)
_attr_init = _sig(libc, "posix_spawnattr_init", ctypes.c_int, _attr_p)
_attr_destroy = _sig(libc, "posix_spawnattr_destroy", ctypes.c_int, _attr_p)
_attr_flags = _sig(libc, "posix_spawnattr_setflags", ctypes.c_int, _attr_p, ctypes.c_short)
_fa_init = _sig(libc, "posix_spawn_file_actions_init", ctypes.c_int, _attr_p)
_fa_destroy = _sig(libc, "posix_spawn_file_actions_destroy", ctypes.c_int, _attr_p)
_fa_open = _sig(libc, "posix_spawn_file_actions_addopen", ctypes.c_int, _attr_p, ctypes.c_int,
                ctypes.c_char_p, ctypes.c_int, ctypes.c_uint16)
_spawn = _sig(libc, "posix_spawn", ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p,
              _attr_p, _attr_p, ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_char_p))
_SETSID, _CLOEXEC_DEFAULT = 0x0400, 0x4000


def spawn_detached(exe, args, env):
    """Jalankan program di sesi sendiri, sebagai pemilik izinnya sendiri.

    Tanpa 'disclaim', macOS menganggap Terminal/Python yang meminta mikrofon saat
    Roblox memakai voice chat, lalu menutup Roblox."""
    attr, actions = _p(), _p()
    _attr_init(ctypes.byref(attr))
    _fa_init(ctypes.byref(actions))
    try:
        _attr_flags(ctypes.byref(attr), _SETSID | _CLOEXEC_DEFAULT)
        try:
            _sig(libc, "responsibility_spawnattrs_setdisclaim", ctypes.c_int, _attr_p,
                 ctypes.c_int)(ctypes.byref(attr), 1)
        except AttributeError:
            pass
        _fa_open(ctypes.byref(actions), 0, b"/dev/null", os.O_RDONLY, 0)
        _fa_open(ctypes.byref(actions), 1, b"/dev/null", os.O_WRONLY, 0)
        _fa_open(ctypes.byref(actions), 2, b"/dev/null", os.O_WRONLY, 0)
        argv = [os.fsencode(a) for a in [exe, *args]]
        envp = [os.fsencode(f"{k}={v}") for k, v in env.items()]
        c_argv = (ctypes.c_char_p * (len(argv) + 1))(*argv, None)
        c_envp = (ctypes.c_char_p * (len(envp) + 1))(*envp, None)
        pid = ctypes.c_int(0)
        rc = _spawn(ctypes.byref(pid), os.fsencode(exe), ctypes.byref(actions), ctypes.byref(attr),
                    c_argv, c_envp)
        if rc:
            raise OSError(rc, os.strerror(rc))
    finally:
        _fa_destroy(ctypes.byref(actions))
        _attr_destroy(ctypes.byref(attr))
    child = pid.value
    _children.add(child)

    def reap():     # tanpa ini proses yang sudah keluar tetap tercatat (zombie)
        try:
            os.waitpid(child, 0)
        except OSError:
            pass
        _children.discard(child)
    threading.Thread(target=reap, daemon=True).start()
    return child


def start_client(url, uid, settings_file):
    app = roblox_app()
    if not app:
        raise OSError("Roblox.app tidak ditemukan. Instal Roblox dari roblox.com, "
                      "lalu buka sekali")
    home = _prepare_profile(uid, settings_file)
    env = dict(os.environ, HOME=home, CFFIXED_USER_HOME=home)
    prepare_multi_instance()
    return spawn_detached(os.path.join(app, "Contents", "MacOS", "RobloxPlayer"),
                          ["-protocolString", url], env)


def keep_awake():
    """Cegah Mac tertidur sendiri selama MultiRBX terbuka (layar tetap boleh mati)."""
    try:
        return subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])
    except OSError:
        return None


def open_folder(path):
    subprocess.Popen(["/usr/bin/open", path])


# ---- Keychain ------------------------------------------------------------------
_u32p, _pp = ctypes.POINTER(_u32), ctypes.POINTER(_p)
_kc_find = _sig(SEC, "SecKeychainFindGenericPassword", _i32, _p, _u32, ctypes.c_char_p, _u32,
                ctypes.c_char_p, _u32p, _pp, _pp)
_kc_add = _sig(SEC, "SecKeychainAddGenericPassword", _i32, _p, _u32, ctypes.c_char_p, _u32,
               ctypes.c_char_p, _u32, ctypes.c_char_p, _pp)
_kc_modify = _sig(SEC, "SecKeychainItemModifyAttributesAndData", _i32, _p, _p, _u32, ctypes.c_char_p)
_kc_free = _sig(SEC, "SecKeychainItemFreeContent", _i32, _p, _p)
_kc_delete = _sig(SEC, "SecKeychainItemDelete", _i32, _p)
_NOT_FOUND = -25300
KEYCHAIN_SERVICE = b"MultiRBX"
KEYCHAIN_ACCOUNT = b"accounts"


def _kc_error(status):
    if status in (-128, -25293, -25308):
        return OSError("Akses Keychain ditolak. Buka lagi MultiRBX lalu pilih 'Always Allow'.")
    return OSError(f"Keychain gagal (kode {status}).")


def load_secret(service=KEYCHAIN_SERVICE):
    """Isi rahasia dari Keychain, atau None jika belum ada."""
    size, data = _u32(0), _p()
    st = _kc_find(None, len(service), service, len(KEYCHAIN_ACCOUNT), KEYCHAIN_ACCOUNT,
                  ctypes.byref(size), ctypes.byref(data), None)
    if st == _NOT_FOUND:
        return None
    if st:
        raise _kc_error(st)
    try:
        return ctypes.string_at(data, size.value)
    finally:
        _kc_free(None, data)


def _find_item(service):
    item = _p()
    st = _kc_find(None, len(service), service, len(KEYCHAIN_ACCOUNT), KEYCHAIN_ACCOUNT,
                  None, None, ctypes.byref(item))
    if st == _NOT_FOUND:
        return None
    if st:
        raise _kc_error(st)
    return item


def save_secret(data, service=KEYCHAIN_SERVICE):
    item = _find_item(service)
    if item is None:
        st = _kc_add(None, len(service), service, len(KEYCHAIN_ACCOUNT), KEYCHAIN_ACCOUNT,
                     len(data), data, None)
    else:
        st = _kc_modify(item, None, len(data), data)
        _release(item)
    if st:
        raise _kc_error(st)


def delete_secret(service=KEYCHAIN_SERVICE):
    item = _find_item(service)
    if item is not None:
        _kc_delete(item)
        _release(item)
