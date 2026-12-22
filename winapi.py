"""Win32 helpers for MultiRBX: multi-instance, processes, RAM trimming, DPAPI.

Hanya memakai pustaka standar Python (ctypes). Khusus Windows.
"""
import ctypes
import ctypes.wintypes as wt
import struct

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

ROBLOX_EXE = "robloxplayerbeta.exe"
HAS_RAM_CONTROL = True
AFK_BLOCKED_HINT = "layar terkunci / RDP terputus? pakai tetap-aktif-rdp.bat"
STORAGE_NOTE = "Data akun dienkripsi dengan Windows DPAPI: hanya user Windows ini yang bisa membukanya."

# ---- konstanta Win32 ---------------------------------------------------------
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_QUOTA = 0x0100
PROCESS_SET_INFORMATION = 0x0200
PROCESS_VM_READ = 0x0010
PROCESS_DUP_HANDLE = 0x0040
DUPLICATE_CLOSE_SOURCE = 0x1
DUPLICATE_SAME_ACCESS = 0x2
TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

PRIORITY = {
    "Normal": 0x20,
    "Di bawah normal": 0x4000,
    "Rendah (Idle)": 0x40,
}

kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateEventW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel32.OpenEventW.restype = wt.HANDLE
kernel32.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
kernel32.DuplicateHandle.argtypes = [wt.HANDLE, wt.HANDLE, wt.HANDLE,
                                     ctypes.POINTER(wt.HANDLE), wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.K32EmptyWorkingSet.argtypes = [wt.HANDLE]
kernel32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.LocalFree.argtypes = [ctypes.c_void_p]
kernel32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
ntdll.NtQuerySystemInformation.restype = ctypes.c_long
ntdll.NtQuerySystemInformation.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
                                           ctypes.POINTER(ctypes.c_ulong)]
ntdll.NtQueryObject.restype = ctypes.c_long
ntdll.NtQueryObject.argtypes = [wt.HANDLE, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
                                ctypes.POINTER(ctypes.c_ulong)]


# ---- daftar proses -----------------------------------------------------------
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


def list_pids(exe_name=ROBLOX_EXE):
    """PID semua proses dengan nama exe tertentu (tanpa beda huruf besar/kecil)."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    pids = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == exe_name.lower():
                pids.append(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return pids


# ---- memori ------------------------------------------------------------------
class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


def memory_of(pid):
    """(working_set_bytes, private_bytes) atau None jika proses tidak bisa dibuka."""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        c = PROCESS_MEMORY_COUNTERS_EX()
        c.cb = ctypes.sizeof(c)
        if not kernel32.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
            return None
        return c.WorkingSetSize, c.PrivateUsage
    finally:
        kernel32.CloseHandle(h)


def trim_memory(pid):
    """Keluarkan halaman memori proses dari RAM fisik (EmptyWorkingSet)."""
    h = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        return bool(kernel32.K32EmptyWorkingSet(h))
    finally:
        kernel32.CloseHandle(h)


def terminate(pid):
    h = kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if not h:
        return False
    try:
        return bool(kernel32.TerminateProcess(h, 0))
    finally:
        kernel32.CloseHandle(h)


kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]


# ---- kunci RAM (batas keras working set) --------------------------------------
# Windows dilarang memberi proses lebih dari N MB RAM fisik. Sisanya tetap milik
# proses (commit), tetapi dititipkan di daftar standby / pagefile. Roblox tidak
# dimodifikasi: ini aturan kuota bawaan Windows.
QUOTA_LIMITS_HARDWS_MIN_DISABLE = 0x2
QUOTA_LIMITS_HARDWS_MAX_ENABLE = 0x4
QUOTA_LIMITS_HARDWS_MAX_DISABLE = 0x8
kernel32.SetProcessWorkingSetSizeEx.argtypes = [wt.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wt.DWORD]
kernel32.GetProcessWorkingSetSizeEx.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_size_t),
                                                ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(wt.DWORD)]


def set_ram_cap(pid, mb):
    """Kunci RAM fisik proses ke `mb` MB. mb <= 0 melepas kunci."""
    h = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        if mb and mb > 0:
            flags = QUOTA_LIMITS_HARDWS_MIN_DISABLE | QUOTA_LIMITS_HARDWS_MAX_ENABLE
            return bool(kernel32.SetProcessWorkingSetSizeEx(h, 1 << 20, int(mb) << 20, flags))
        flags = QUOTA_LIMITS_HARDWS_MIN_DISABLE | QUOTA_LIMITS_HARDWS_MAX_DISABLE
        return bool(kernel32.SetProcessWorkingSetSizeEx(h, 1 << 20, 8192 << 20, flags))
    finally:
        kernel32.CloseHandle(h)


def ram_cap_of(pid):
    """Batas keras yang sedang berlaku (MB), atau 0 jika tidak dikunci."""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return 0
    try:
        lo, hi, flags = ctypes.c_size_t(), ctypes.c_size_t(), wt.DWORD()
        if not kernel32.GetProcessWorkingSetSizeEx(h, ctypes.byref(lo), ctypes.byref(hi), ctypes.byref(flags)):
            return 0
        return hi.value >> 20 if flags.value & QUOTA_LIMITS_HARDWS_MAX_ENABLE else 0
    finally:
        kernel32.CloseHandle(h)


_SYSTEM_PROCESS_INFORMATION = 5


def process_stats(pids):
    """Statistik per proses dari kernel: {pid: (ram_fisik_private, commit, hard_faults, total_faults)}.

    ram_fisik_private = angka 'Memory' di Task Manager; hard_faults = berapa kali
    memori harus dibaca dari disk (pagefile) sejak proses dimulai."""
    want = set(pids)
    size = 1 << 20
    while size <= 64 << 20:
        buf = ctypes.create_string_buffer(size)
        need = ctypes.c_ulong(0)
        st = ntdll.NtQuerySystemInformation(_SYSTEM_PROCESS_INFORMATION, buf, size, ctypes.byref(need))
        if st == _STATUS_INFO_LENGTH_MISMATCH:
            size = max(size * 2, need.value + 65536)
            continue
        if st < 0:
            return {}
        out, off, raw = {}, 0, buf.raw
        while True:
            nxt = struct.unpack_from("<I", raw, off)[0]
            pid = struct.unpack_from("<Q", raw, off + 80)[0]
            if pid in want:
                ws_private = struct.unpack_from("<q", raw, off + 8)[0]
                hard = struct.unpack_from("<I", raw, off + 16)[0]
                faults = struct.unpack_from("<I", raw, off + 128)[0]
                commit = struct.unpack_from("<Q", raw, off + 200)[0]
                out[pid] = (ws_private, commit, hard, faults)
            if not nxt:
                return out
            off += nxt
    return {}


def commit_available():
    """Sisa 'commit' sistem (RAM + pagefile yang masih bisa dipakai), dalam byte."""
    s = MEMORYSTATUSEX()
    s.dwLength = ctypes.sizeof(s)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.ullAvailPageFile


def set_priority(pid, priority_class):
    h = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
    if not h:
        return False
    try:
        return bool(kernel32.SetPriorityClass(h, priority_class))
    finally:
        kernel32.CloseHandle(h)


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def system_memory():
    """(total_bytes, available_bytes, load_percent)."""
    s = MEMORYSTATUSEX()
    s.dwLength = ctypes.sizeof(s)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.ullTotalPhys, s.ullAvailPhys, s.dwMemoryLoad


# ---- jendela -----------------------------------------------------------------
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def windows_of(pids, visible_only=True):
    """Jendela utama (yang punya judul) milik PID tertentu."""
    pids = set(pids)
    found = []

    def cb(hwnd, _):
        if not visible_only or user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids and user32.GetWindowTextLengthW(hwnd) > 0:
                found.append((hwnd, pid.value))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def minimize_windows(pids):
    n = 0
    for hwnd, _ in windows_of(pids):
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        n += 1
    return n


def hide_windows(pids):
    """Jalankan di latar belakang: minimize dulu, lalu sembunyikan dari layar & taskbar.

    Jendela tetap berstatus 'minimized', sehingga Roblox berhenti menggambar layar
    (GPU hampir nol) sementara game & koneksi tetap berjalan."""
    hwnds = []
    for hwnd, _ in windows_of(pids):
        user32.ShowWindow(hwnd, 6)   # SW_MINIMIZE
        user32.ShowWindow(hwnd, 0)   # SW_HIDE
        hwnds.append(hwnd)
    return hwnds


def show_windows(pids):
    """Kembalikan jendela yang disembunyikan (tetap minimized di taskbar)."""
    n = 0
    for hwnd, _ in windows_of(pids, visible_only=False):
        if not user32.IsWindowVisible(hwnd) and user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 7)  # SW_SHOWMINNOACTIVE
            n += 1
    return n


def hidden_count(pids):
    return sum(1 for hwnd, _ in windows_of(pids, visible_only=False)
               if not user32.IsWindowVisible(hwnd) and user32.IsIconic(hwnd))


# ---- anti-AFK: kirim tombol ke jendela Roblox ---------------------------------
# Roblox membaca input mentah: PostMessage ke jendela tidak dihitung sebagai
# aktivitas. Jadi jendela dibawa ke depan sebentar (tak terlihat, alpha 0),
# tombol dikirim lewat SendInput, lalu semuanya dikembalikan seperti semula.
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
user32.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.DWORD, ctypes.c_ubyte, wt.DWORD]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.IsWindowVisible.argtypes = [wt.HWND]

VK_LEFT, VK_RIGHT, VK_SPACE = 0x25, 0x27, 0x20
AFK_KEYS = {
    "Panah Kiri+Kanan (putar kamera)": [VK_LEFT, VK_RIGHT],
    "Spasi (lompat)": [VK_SPACE],
}
_EXTENDED = {VK_LEFT, VK_RIGHT}
GWL_EXSTYLE, WS_EX_LAYERED, LWA_ALPHA = -20, 0x80000, 0x2


def _send(inp):
    return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) == 1


def _key(vk, up):
    flags = 0x0008  # KEYEVENTF_SCANCODE
    if vk in _EXTENDED:
        flags |= 0x0001
    if up:
        flags |= 0x0002
    scan = user32.MapVirtualKeyW(vk, 0)
    return _send(_INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags, 0, 0))))


def _nudge_mouse():
    """Gerakan mouse 0 piksel: membuat proses ini pemilik input terakhir, agar
    Windows mengizinkan SetForegroundWindow. Kursor tidak bergerak."""
    return _send(_INPUT(type=0, u=_INPUTUNION(mi=_MOUSEINPUT(0, 0, 0, 0x0001, 0, 0))))


def idle_seconds():
    """Berapa detik pengguna PC tidak menyentuh keyboard/mouse."""
    info = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


def _set_alpha(hwnd, alpha):
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if alpha is None:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
        return
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
    user32.SetLayeredWindowAttributes(hwnd, 0, alpha, LWA_ALPHA)


def main_window(pid):
    """Jendela utama Roblox milik pid: yang terlihat, atau yang kita sembunyikan."""
    wins = windows_of([pid]) or [(h, p) for h, p in windows_of([pid], visible_only=False)
                                  if user32.IsIconic(h)]
    return wins[0][0] if wins else None


def anti_afk_tap(pid, keys, hold=0.08):
    """Kirim satu ketukan tombol ke client `pid` lalu kembalikan keadaan semula.

    Mengembalikan 'ok', 'no-window' atau 'blocked' (input ditolak Windows, mis.
    layar terkunci atau sesi RDP terputus)."""
    import time
    hwnd = main_window(pid)
    if not hwnd:
        return "no-window"
    prev = user32.GetForegroundWindow()
    was_hidden = not user32.IsWindowVisible(hwnd)
    was_min = bool(user32.IsIconic(hwnd))
    ok = True
    try:
        if was_hidden or was_min:
            _set_alpha(hwnd, 0)                 # tak terlihat selama dipakai
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        _nudge_mouse()
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        if user32.GetForegroundWindow() != hwnd:
            return "blocked"
        for i, vk in enumerate(keys):
            if i:
                time.sleep(0.15)
            ok = _key(vk, False) and ok
            time.sleep(hold)
            for _ in range(3):                  # pastikan tombol dilepas
                if _key(vk, True):
                    break
                time.sleep(0.05)
            else:
                ok = False
        time.sleep(0.1)
    finally:
        if was_hidden or was_min:
            user32.ShowWindow(hwnd, 6)          # SW_MINIMIZE
            if was_hidden:
                user32.ShowWindow(hwnd, 0)      # SW_HIDE
            _set_alpha(hwnd, None)
        if prev and prev != hwnd and user32.IsWindow(prev):
            _nudge_mouse()
            user32.SetForegroundWindow(prev)
    return "ok" if ok else "blocked"


def foreground_window():
    return user32.GetForegroundWindow()


def open_folder(path):
    import os
    os.startfile(path)


def set_window_title(pid, title):
    for hwnd, _ in windows_of([pid]):
        user32.SetWindowTextW(hwnd, title)


# ---- multi-instance ----------------------------------------------------------
_held = []


def hold_singleton_mutex():
    """Pegang ROBLOX_singletonMutex lebih dulu (trik lama, untuk build lama).

    Mengembalikan False jika mutex sudah ada (Roblox sudah terbuka)."""
    h = kernel32.CreateMutexW(None, True, "ROBLOX_singletonMutex")
    already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    if h:
        _held.append(h)
    return bool(h) and not already


_ENTRY = struct.Struct("<QQQIHHII")  # SYSTEM_HANDLE_TABLE_ENTRY_INFO_EX (64-bit), 40 byte
_SYSTEM_EXTENDED_HANDLE_INFORMATION = 64
_OBJECT_NAME_INFORMATION = 1
_STATUS_INFO_LENGTH_MISMATCH = ctypes.c_long(0xC0000004).value


def _handle_table():
    size = 1 << 20
    while size <= 512 << 20:
        buf = ctypes.create_string_buffer(size)
        need = ctypes.c_ulong(0)
        st = ntdll.NtQuerySystemInformation(_SYSTEM_EXTENDED_HANDLE_INFORMATION, buf, size,
                                            ctypes.byref(need))
        if st == _STATUS_INFO_LENGTH_MISMATCH:
            size = max(size * 2, need.value + need.value // 8)
            continue
        if st < 0:
            return []
        count = struct.unpack_from("<Q", buf, 0)[0]
        raw = buf.raw[16:16 + count * _ENTRY.size]
        return list(_ENTRY.iter_unpack(raw))
    return []


def _object_name(handle):
    buf = ctypes.create_string_buffer(4096)
    if ntdll.NtQueryObject(handle, _OBJECT_NAME_INFORMATION, buf, 4096, None) < 0:
        return None
    length, _, ptr = struct.unpack_from("<HHxxxxQ", buf, 0)
    if not ptr or not length:
        return None
    return ctypes.wstring_at(ptr, length // 2)


def close_named_events(pids, suffix="ROBLOX_singletonEvent"):
    """Tutup handle event bernama `...\\<suffix>` di dalam proses `pids`.

    Klien Roblox modern memeriksa nama ROBLOX_singletonEvent saat start: jika ada,
    ia menyerahkan ke instance lama lalu keluar. Menutup handle itu dari luar
    menghapus namanya tanpa menutup game yang sedang berjalan, sehingga klien
    berikutnya bisa terbuka. Mengembalikan jumlah handle yang ditutup."""
    pids = set(pids)
    if not pids:
        return 0
    me = kernel32.GetCurrentProcess()
    my_pid = kernel32.GetCurrentProcessId()
    probe = kernel32.CreateEventW(None, False, False, None)  # untuk tahu indeks tipe "Event"
    try:
        table = _handle_table()
        event_type = next((e[5] for e in table if e[1] == my_pid and e[2] == probe), None)
    finally:
        kernel32.CloseHandle(probe)
    if event_type is None:
        return 0
    closed = 0
    want = "\\" + suffix.lower()
    for pid in pids:
        proc = kernel32.OpenProcess(PROCESS_DUP_HANDLE, False, pid)
        if not proc:
            continue
        try:
            for e in table:
                if e[1] != pid or e[5] != event_type:
                    continue
                copy = wt.HANDLE()
                if not kernel32.DuplicateHandle(proc, e[2], me, ctypes.byref(copy), 0, False,
                                                DUPLICATE_SAME_ACCESS):
                    continue
                try:
                    name = _object_name(copy) or ""
                finally:
                    kernel32.CloseHandle(copy)
                if name.lower().endswith(want):
                    dummy = wt.HANDLE()
                    if kernel32.DuplicateHandle(proc, e[2], me, ctypes.byref(dummy), 0, False,
                                                DUPLICATE_CLOSE_SOURCE):
                        kernel32.CloseHandle(dummy)
                        closed += 1
        finally:
            kernel32.CloseHandle(proc)
    return closed


def prepare_multi_instance():
    """Panggil sebelum setiap peluncuran. Mengembalikan jumlah event yang dibuka kuncinya."""
    return close_named_events(list_pids())


# ---- DPAPI (enkripsi data akun, terikat ke user Windows ini) -----------------
class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_ENTROPY = b"MultiRBX-accounts-v1"


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _crypt(fn, data):
    inp, _k1 = _blob(data)
    ent, _k2 = _blob(_ENTROPY)
    out = DATA_BLOB()
    if not fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "DPAPI gagal")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(data: bytes) -> bytes:
    return _crypt(crypt32.CryptProtectData, data)


def unprotect(data: bytes) -> bytes:
    return _crypt(crypt32.CryptUnprotectData, data)
