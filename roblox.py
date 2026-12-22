"""Roblox: penyimpanan akun, validasi cookie, peluncuran game, FPS cap."""
import json
import os
import random
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

if sys.platform == "darwin":
    import macapi as winapi
else:
    import winapi

IS_MAC = sys.platform == "darwin"

APP_DIR = winapi.DATA_DIR if IS_MAC else os.path.join(os.environ.get("APPDATA", "."), "MultiRBX")
ACCOUNTS_FILE = os.path.join(APP_DIR, "accounts.dat")
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) MultiRBX/1.0" if IS_MAC else
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MultiRBX/1.0")
# Python dari python.org di Mac belum punya sertifikat; pakai milik sistem.
_MAC_CERTS = "/etc/ssl/cert.pem"
SSL_CONTEXT = (ssl.create_default_context(cafile=_MAC_CERTS)
               if IS_MAC and os.path.isfile(_MAC_CERTS) else None)


# ---- penyimpanan --------------------------------------------------------------
def load_accounts():
    if IS_MAC:
        data = winapi.load_secret()
        return json.loads(data.decode("utf-8")) if data else []
    if not os.path.exists(ACCOUNTS_FILE):
        return []
    with open(ACCOUNTS_FILE, "rb") as f:
        return json.loads(winapi.unprotect(f.read()).decode("utf-8"))


def save_accounts(accounts):
    if IS_MAC:
        winapi.save_secret(json.dumps(accounts).encode("utf-8"))
        return
    os.makedirs(APP_DIR, exist_ok=True)
    data = winapi.protect(json.dumps(accounts).encode("utf-8"))
    tmp = ACCOUNTS_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, ACCOUNTS_FILE)


DEFAULT_SETTINGS = {
    "place": "",
    "launch_delay": 10,
    "auto_trim": True,
    "trim_interval": 60,
    "priority": "Di bawah normal",
    "minimize_after_launch": True,
    "background_after_launch": True,
    "low_graphics": False,
    "fps_cap": 0,
    "anti_afk": True,
    "anti_afk_minutes": 10,
    "anti_afk_key": "Panah Kiri+Kanan (putar kamera)",
    "auto_reconnect": True,
    "ram_cap_mb": 0,
    "ram_cap_bg_only": True,
}
if IS_MAC:  # belum terbukti Roblox tetap lancar saat disembunyikan di macOS
    DEFAULT_SETTINGS.update(background_after_launch=False, minimize_after_launch=False)


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s.update(json.load(f))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)


# ---- HTTP -------------------------------------------------------------------
class RobloxError(Exception):
    pass


def clean_cookie(raw):
    raw = raw.strip().strip('"')
    if raw.lower().startswith(".roblosecurity="):
        raw = raw.split("=", 1)[1]
    return raw.strip()


def _request(url, cookie, method="GET", body=None, headers=None):
    h = {"User-Agent": UA, "Cookie": ".ROBLOSECURITY=" + cookie, "Accept": "application/json"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=20, context=SSL_CONTEXT)


def account_info(cookie):
    """Cek cookie. Mengembalikan dict {id, name, displayName}."""
    try:
        with _request("https://users.roblox.com/v1/users/authenticated", cookie) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise RobloxError("Cookie tidak valid atau sudah kedaluwarsa.") from None
        raise RobloxError(f"Roblox menjawab HTTP {e.code}.") from None
    except urllib.error.URLError as e:
        raise RobloxError(f"Tidak bisa terhubung: {e.reason}") from None


def auth_ticket(cookie):
    """Minta authentication ticket (sekali pakai) untuk meluncurkan client."""
    url = "https://auth.roblox.com/v1/authentication-ticket/"
    headers = {"Referer": "https://www.roblox.com/", "Origin": "https://www.roblox.com"}
    for _ in range(2):
        try:
            with _request(url, cookie, "POST", {}, headers) as r:
                ticket = r.headers.get("rbx-authentication-ticket")
                if ticket:
                    return ticket
                raise RobloxError("Roblox tidak memberi ticket.")
        except urllib.error.HTTPError as e:
            token = e.headers.get("x-csrf-token")
            if e.code == 403 and token and headers.get("X-CSRF-TOKEN") != token:
                headers["X-CSRF-TOKEN"] = token
                continue
            if e.code == 401:
                raise RobloxError("Cookie tidak valid atau sudah kedaluwarsa.") from None
            raise RobloxError(f"Gagal minta ticket: HTTP {e.code}.") from None
        except urllib.error.URLError as e:
            raise RobloxError(f"Tidak bisa terhubung: {e.reason}") from None
    raise RobloxError("Gagal minta ticket (CSRF).")


# ---- tujuan game ------------------------------------------------------------
def parse_target(text):
    """Dari Place ID / link game ke dict {place, job, link_code}.

    Contoh yang diterima:
      1818
      https://www.roblox.com/games/1818/Nama
      https://www.roblox.com/games/1818?privateServerLinkCode=ABC
      1818 <job-id>     (masuk server tertentu)
    """
    text = (text or "").strip()
    if not text:
        raise RobloxError("Isi Place ID atau link game dulu.")
    parts = text.split()
    m = re.search(r"/games/(\d+)", parts[0]) or re.fullmatch(r"(\d+)", parts[0])
    if not m:
        raise RobloxError("Place ID / link tidak dikenali. Contoh: https://www.roblox.com/games/1818")
    target = {"place": m.group(1), "job": None, "link_code": None}
    q = urllib.parse.parse_qs(urllib.parse.urlparse(parts[0]).query)
    if q.get("privateServerLinkCode"):
        target["link_code"] = q["privateServerLinkCode"][0]
    if len(parts) > 1 and re.fullmatch(r"[0-9a-fA-F-]{36}", parts[1]):
        target["job"] = parts[1]
    return target


def launch_url(ticket, target, tracker_id=None):
    tracker_id = tracker_id or str(random.randint(10**11, 10**12 - 1))
    q = {"browserTrackerId": tracker_id, "placeId": target["place"],
         "isPlayTogetherGame": "false", "joinAttemptId": str(uuid.uuid4()),
         "joinAttemptOrigin": "PlayButton"}
    if target.get("link_code"):
        q["request"] = "RequestPrivateGame"
        q["linkCode"] = target["link_code"]
    elif target.get("job"):
        q["request"] = "RequestGameJob"
        q["gameId"] = target["job"]
    else:
        q["request"] = "RequestGame"
    place_launcher = "https://assetgame.roblox.com/game/PlaceLauncher.ashx?" + urllib.parse.urlencode(q)
    return ("roblox-player:1+launchmode:play+gameinfo:" + ticket +
            "+launchtime:" + str(int(time.time() * 1000)) +
            "+placelauncherurl:" + urllib.parse.quote(place_launcher, safe="") +
            "+browsertrackerid:" + tracker_id +
            "+robloxLocale:en_us+gameLocale:en_us+channel:+LaunchExp:InApp")


def launch(account, target):
    """Luncurkan satu akun. Mengembalikan PID client game baru (atau None).

    Proses Roblox pertama yang muncul kadang hanya peluncur yang langsung keluar,
    jadi yang dipilih adalah proses baru yang punya jendela game."""
    before = set(winapi.list_pids())
    if load_settings().get("low_graphics"):
        try:
            set_low_graphics(True)  # Roblox yang keluar bisa menimpa file ini; pasang lagi
        except OSError:
            pass
    winapi.prepare_multi_instance()
    ticket = auth_ticket(account["cookie"])
    url = launch_url(ticket, target)
    if IS_MAC:
        first = winapi.start_client(url, account["id"], GLOBAL_SETTINGS)
        before.discard(first)
    else:
        os.startfile(url)
    new = set()
    for _ in range(120):  # tunggu sampai 60 detik
        time.sleep(0.5)
        new = set(winapi.list_pids()) - before
        with_window = [p for p in new if winapi.windows_of([p])]
        if with_window:
            return with_window[0]
    alive = sorted(set(winapi.list_pids()) & new)
    return alive[0] if alive else None


# ---- sesi yang diluncurkan (untuk auto-reconnect), bertahan saat app dibuka ulang
SESSIONS_FILE = os.path.join(APP_DIR, "sessions.json")


def load_sessions():
    try:
        with open(SESSIONS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    alive = set(winapi.list_pids())
    out = {}
    for uid, s in data.items():
        if s.get("pid") in alive or s.get("pid") is None:
            out[int(uid)] = s
    return out


def save_sessions(sessions):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in sessions.items()}, f)


# ---- deteksi disconnect dari log Roblox ----------------------------------------
LOG_DIR = winapi.LOG_DIR if IS_MAC else os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "logs")
_USERID = re.compile(r"userid:(\d+)")
_DISCONNECT = re.compile(r"Client has been disconnected with reason: ([^\r\n]*)|"
                         r"Lost connection with reason : ([^\r\n]*)|"
                         r"Disconnection Notification\. Reason: ([^\r\n]*)|"
                         r"Sending disconnect with reason: (\d+)")


class LogWatcher:
    """Membaca log client Roblox sedikit demi sedikit dan mencatat disconnect per akun."""

    def __init__(self, log_dir=None):
        self.log_dir = log_dir
        self.cursor = {}   # path -> offset
        self.owner = {}    # path -> user id
        self.started = time.time()

    def poll(self):
        """Mengembalikan daftar (user_id, alasan) disconnect baru sejak poll sebelumnya."""
        found = []
        if self.log_dir:
            dirs = [self.log_dir]
        else:
            dirs = winapi.log_dirs() if IS_MAC else [LOG_DIR]
        paths = []
        for d in dirs:
            try:
                paths += [os.path.join(d, n) for n in os.listdir(d)]
            except OSError:
                continue
        for path in paths:
            name = os.path.basename(path)
            if "_Player_" not in name or "CrashHandler" in name or not name.endswith(".log"):
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            if path not in self.cursor:
                if st.st_mtime < time.time() - 86400:      # log lebih dari sehari: abaikan
                    self.cursor[path] = float("inf")
                    continue
                # di macOS st_ctime = waktu diubah; waktu dibuat ada di st_birthtime
                created = getattr(st, "st_birthtime", st.st_ctime)
                if created >= self.started - 5:           # log baru: baca dari awal
                    self.cursor[path] = 0
                else:                                     # log lama: cukup cari pemiliknya
                    self.cursor[path] = st.st_size
                    try:
                        with open(path, "rb") as f:
                            m = _USERID.search(f.read(st.st_size).decode("utf-8", "replace"))
                        if m:
                            self.owner[path] = int(m.group(1))
                    except OSError:
                        pass
            if st.st_size <= self.cursor[path]:
                continue
            try:
                with open(path, "rb") as f:
                    f.seek(self.cursor[path])
                    chunk = f.read(st.st_size - self.cursor[path]).decode("utf-8", "replace")
            except OSError:
                continue
            self.cursor[path] = st.st_size
            if path not in self.owner:
                m = _USERID.search(chunk)
                if m:
                    self.owner[path] = int(m.group(1))
            for m in _DISCONNECT.finditer(chunk):
                uid = self.owner.get(path)
                if uid:
                    reason = next(g for g in m.groups() if g is not None).strip()
                    found.append((uid, reason))
        return found


def is_permanent(reason):
    """Disconnect yang tidak perlu diulang (ban, sesi dipakai di tempat lain)."""
    r = reason.lower()
    return any(w in r for w in ("banned", "ban ", "another device", "same account launched"))


# ---- grafis rendah (GlobalBasicSettings_13.xml) -----------------------------
GLOBAL_SETTINGS = os.path.join(
    winapi.ROBLOX_DIR if IS_MAC else os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox"),
    "GlobalBasicSettings_13.xml")
GLOBAL_BACKUP = GLOBAL_SETTINGS + ".multirbx-backup"

LOW_GRAPHICS = [("int", "GraphicsQualityLevel", "1"), ("token", "SavedQualityLevel", "1"),
                ("int", "QualityResetLevel", "1"), ("bool", "MaxQualityEnabled", "false")]


def _upsert(xml, kind, name, value):
    pattern = re.compile(r'<(\w+) name="%s">[^<]*</\1>' % re.escape(name))
    element = f'<{kind} name="{name}">{value}</{kind}>'
    if pattern.search(xml):
        return pattern.sub(element, xml, count=1)
    m = re.search(r'class="UserGameSettings"[^>]*>\s*<Properties>', xml)
    if not m:
        return xml
    return xml[:m.end()] + "\n\t\t\t" + element + xml[m.end():]


def set_low_graphics(on):
    """Grafis paling rendah untuk semua client (dibaca Roblox saat start).

    Salinan asli disimpan sekali; mematikan opsi ini mengembalikannya."""
    if not os.path.isfile(GLOBAL_SETTINGS):
        raise OSError("GlobalBasicSettings_13.xml tidak ditemukan. Buka Roblox sekali dulu.")
    if not on:
        if os.path.isfile(GLOBAL_BACKUP):
            os.replace(GLOBAL_BACKUP, GLOBAL_SETTINGS)
        return
    with open(GLOBAL_SETTINGS, encoding="utf-8") as f:
        xml = f.read()
    if not os.path.isfile(GLOBAL_BACKUP):
        with open(GLOBAL_BACKUP, "w", encoding="utf-8") as f:
            f.write(xml)
    for kind, name, value in LOW_GRAPHICS:
        xml = _upsert(xml, kind, name, value)
    with open(GLOBAL_SETTINGS, "w", encoding="utf-8") as f:
        f.write(xml)


# ---- FPS cap (ClientAppSettings.json) ---------------------------------------
def roblox_version_dirs():
    roots = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "Versions")]
    out = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            d = os.path.join(root, name)
            if os.path.isfile(os.path.join(d, "RobloxPlayerBeta.exe")):
                out.append(d)
    return out


FPS_CHOICES = [30, 60, 75, 120, 144, 240]


def apply_fps_cap(fps):
    """Batas FPS lewat pengaturan resmi Roblox 'Maximum Frame Rate' (FramerateCap).

    Roblox sekarang menolak FastFlag DFIntTaskSchedulerTargetFps ("Denied local
    configuration"), jadi flag itu dihapus dan FramerateCap yang dipakai.
    Berlaku untuk client yang dibuka sesudahnya."""
    for d in roblox_version_dirs():
        path = os.path.join(d, "ClientSettings", "ClientAppSettings.json")
        try:
            with open(path, encoding="utf-8") as f:
                flags = json.load(f)
        except (OSError, ValueError):
            continue
        if flags.pop("DFIntTaskSchedulerTargetFps", None) is not None:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(flags, f, indent=2)
    if not os.path.isfile(GLOBAL_SETTINGS):
        raise OSError("GlobalBasicSettings_13.xml tidak ditemukan. Buka Roblox sekali dulu.")
    with open(GLOBAL_SETTINGS, encoding="utf-8") as f:
        xml = f.read()
    xml = _upsert(xml, "int", "FramerateCap", str(int(fps) if fps else -1))
    with open(GLOBAL_SETTINGS, "w", encoding="utf-8") as f:
        f.write(xml)
