"""MultiRBX — pengelola multi akun Roblox yang ringan, dengan pengurang RAM.

Jalankan:  py app.py   (atau klik dua kali MultiRBX.bat; di Mac: MultiRBX.command)
"""
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import ramcap
import roblox

if sys.platform == "darwin":
    import macapi as winapi
else:
    import winapi

IS_MAC = roblox.IS_MAC
RAM_CONTROL = winapi.HAS_RAM_CONTROL

MB = 1024 * 1024
RETRY_DELAYS = [10, 30, 60, 120, 300]   # lalu setiap 10 menit, tanpa batas
STABLE_AFTER = 300                      # 5 menit di game = koneksi dianggap pulih


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MultiRBX — Multi Akun Roblox" + (" + Hemat RAM" if RAM_CONTROL else ""))
        self.geometry("860x700")
        self.minsize(780, 640)
        self.events = queue.Queue()
        self.settings = roblox.load_settings()
        self.titled = set()       # pid yang judul jendelanya sudah diganti
        self.busy = False
        self.last_trim = 0.0
        self.sessions = roblox.load_sessions()  # user id -> {pid, name, target, since}
        self.retry = {}           # user id -> {"attempt": n, "at": waktu}
        self.logs = roblox.LogWatcher()
        self.last_afk = time.time()
        self.afk_running = False
        self.ramcap = ramcap.RamCap()
        try:
            self.accounts = roblox.load_accounts()
        except Exception as e:  # file rusak / dibuat user Windows lain
            messagebox.showerror("MultiRBX", f"Data akun tidak bisa dibuka:\n{e}")
            if IS_MAC:  # Keychain ditolak: jangan lanjut, nanti daftar akun tertimpa kosong
                raise SystemExit(1)
            self.accounts = []

        mutex_ok = winapi.hold_singleton_mutex()
        if IS_MAC:
            winapi.keep_awake()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        nb.add(self._accounts_tab(nb), text="  Akun  ")
        nb.add(self._ram_tab(nb), text="  RAM & Client  ")
        nb.add(self._settings_tab(nb), text="  Pengaturan  ")

        self.status = tk.StringVar(value="Siap." if mutex_ok else
                                   "Roblox sudah terbuka sebelum MultiRBX; multi-instance tetap dicoba.")
        ttk.Label(self, textvariable=self.status, anchor="w", relief="sunken").pack(fill="x", padx=8, pady=6)

        for uid, s in self.sessions.items():  # sambung ulang yang tertunda saat app ditutup
            if not s.get("pid"):
                self.retry[uid] = {"attempt": 0, "at": time.time() + 10}
        self._refresh_accounts()
        self.after(200, self._pump)
        self.after(500, self._tick)
        if IS_MAC and self.settings["anti_afk"] and not winapi.can_send_keys():
            self.after(1000, self._ask_key_permission)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------------------------------------------------------- Akun
    def _accounts_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        cols = ("name", "display", "id", "note")
        self.acc_tree = ttk.Treeview(f, columns=cols, show="headings", selectmode="extended")
        for c, text, w in zip(cols, ("Username", "Display name", "User ID", "Catatan"), (170, 170, 110, 200)):
            self.acc_tree.heading(c, text=text)
            self.acc_tree.column(c, width=w, anchor="w")
        self.acc_tree.grid(row=0, column=0, columnspan=6, sticky="nsew")

        bar = ttk.Frame(f)
        bar.grid(row=1, column=0, columnspan=6, sticky="w", pady=6)
        ttk.Button(bar, text="+ Tambah akun (cookie)", command=self._add_account).pack(side="left")
        ttk.Button(bar, text="Catatan", command=self._edit_note).pack(side="left", padx=4)
        ttk.Button(bar, text="Cek cookie", command=self._check_accounts).pack(side="left")
        ttk.Button(bar, text="↑", width=3, command=lambda: self._move(-1)).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="↓", width=3, command=lambda: self._move(1)).pack(side="left")
        ttk.Button(bar, text="Hapus", command=self._remove_accounts).pack(side="left", padx=8)

        ttk.Label(f, text="Game (Place ID / link, opsional + Job ID):").grid(row=2, column=0, sticky="w")
        self.place_var = tk.StringVar(value=self.settings.get("place", ""))
        ttk.Entry(f, textvariable=self.place_var).grid(row=3, column=0, columnspan=4, sticky="ew")
        ttk.Button(f, text="▶ Main (terpilih)", command=lambda: self._launch(selected=True)).grid(row=3, column=4, padx=4)
        ttk.Button(f, text="▶▶ Main semua", command=lambda: self._launch(selected=False)).grid(row=3, column=5)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        return f

    def _refresh_accounts(self):
        self.acc_tree.delete(*self.acc_tree.get_children())
        for i, a in enumerate(self.accounts):
            self.acc_tree.insert("", "end", iid=str(i),
                                 values=(a["name"], a.get("displayName", ""), a["id"], a.get("note", "")))

    def _selected_indexes(self):
        return sorted(int(i) for i in self.acc_tree.selection())

    def _save(self):
        roblox.save_accounts(self.accounts)

    def _add_account(self):
        raw = simpledialog.askstring(
            "Tambah akun",
            "Tempel cookie .ROBLOSECURITY akun Anda.\n"
            "Jangan pernah memberikan cookie ini ke orang lain!",
            parent=self)
        if not raw:
            return
        cookie = roblox.clean_cookie(raw)
        self.status.set("Mengecek cookie…")
        self._run_bg(self._add_account_bg, cookie)

    def _add_account_bg(self, cookie):
        try:
            info = roblox.account_info(cookie)
        except roblox.RobloxError as e:
            self.events.put(("error", str(e)))
            return
        self.events.put(("add_account", {"id": info["id"], "name": info["name"],
                                         "displayName": info.get("displayName", ""),
                                         "cookie": cookie, "note": ""}))

    def _edit_note(self):
        idx = self._selected_indexes()
        if len(idx) != 1:
            return messagebox.showinfo("MultiRBX", "Pilih satu akun dulu.")
        a = self.accounts[idx[0]]
        note = simpledialog.askstring("Catatan", f"Catatan untuk {a['name']}:", initialvalue=a.get("note", ""))
        if note is not None:
            a["note"] = note
            self._save()
            self._refresh_accounts()

    def _move(self, step):
        idx = self._selected_indexes()
        if len(idx) != 1:
            return
        i, j = idx[0], idx[0] + step
        if 0 <= j < len(self.accounts):
            self.accounts[i], self.accounts[j] = self.accounts[j], self.accounts[i]
            self._save()
            self._refresh_accounts()
            self.acc_tree.selection_set(str(j))

    def _remove_accounts(self):
        idx = self._selected_indexes()
        if not idx:
            return
        names = ", ".join(self.accounts[i]["name"] for i in idx)
        if messagebox.askyesno("Hapus akun", f"Hapus dari daftar: {names}?"):
            for i in reversed(idx):
                del self.accounts[i]
            self._save()
            self._refresh_accounts()

    def _check_accounts(self):
        accs = [self.accounts[i] for i in self._selected_indexes()] or list(self.accounts)
        self.status.set(f"Mengecek {len(accs)} akun…")
        self._run_bg(self._check_bg, accs)

    def _check_bg(self, accs):
        bad = []
        for a in accs:
            try:
                info = roblox.account_info(a["cookie"])
                a["displayName"] = info.get("displayName", a.get("displayName", ""))
            except roblox.RobloxError as e:
                bad.append(f"{a['name']}: {e}")
        self.events.put(("checked", (len(accs), bad)))

    def _launch(self, selected):
        if self.busy:
            return messagebox.showinfo("MultiRBX", "Masih meluncurkan akun lain, tunggu sebentar.")
        accs = [self.accounts[i] for i in self._selected_indexes()] if selected else list(self.accounts)
        if not accs:
            return messagebox.showinfo("MultiRBX", "Pilih akun dulu (Ctrl/Shift + klik untuk banyak).")
        try:
            target = roblox.parse_target(self.place_var.get())
        except roblox.RobloxError as e:
            return messagebox.showerror("MultiRBX", str(e))
        self.settings["place"] = self.place_var.get().strip()
        roblox.save_settings(self.settings)
        self.busy = True
        self._run_bg(self._launch_bg, accs, target)

    def _launch_bg(self, accs, target, reconnect=False):
        delay = max(3, int(self.settings.get("launch_delay", 10)))
        for n, a in enumerate(accs, 1):
            word = "Menyambung ulang" if reconnect else f"[{n}/{len(accs)}] Meluncurkan"
            self.events.put(("status", f"{word} {a['name']}…"))
            pid, error, permanent = None, None, False
            try:
                pid = roblox.launch(a, target)
                if pid is None:
                    error = "client tidak muncul dalam 60 detik"
            except roblox.RobloxError as e:
                error = str(e)
                permanent = "Cookie tidak valid" in error
            except OSError as e:
                error = f"Roblox tidak bisa dibuka ({e})"
            self.events.put(("launched", (a, target, pid, error, permanent)))
            if n < len(accs):
                time.sleep(delay)
        self.events.put(("launch_done", len(accs)))

    # ---------------------------------------------------------------- auto-reconnect
    @property
    def pid_owner(self):
        return {s["pid"]: s["name"] for s in self.sessions.values() if s.get("pid")}

    def _schedule_reconnect(self, uid, why):
        s = self.sessions.get(uid)
        if not s or not self.settings.get("auto_reconnect"):
            self.sessions.pop(uid, None)
            roblox.save_sessions(self.sessions)
            self.status.set(f"{s['name'] if s else 'Akun'}: {why}.")
            return
        s["pid"] = None
        r = self.retry.setdefault(uid, {"attempt": 0})
        wait = RETRY_DELAYS[r["attempt"]] if r["attempt"] < len(RETRY_DELAYS) else 600
        r["at"] = time.time() + wait
        r["attempt"] += 1
        roblox.save_sessions(self.sessions)
        self.status.set(f"{s['name']}: {why}. Sambung ulang dalam {wait} detik "
                        f"(percobaan ke-{r['attempt']}).")

    def _watch(self):
        alive = set(winapi.list_pids())
        # 1) client yang tertutup / crash
        for uid, s in list(self.sessions.items()):
            if s.get("pid") and s["pid"] not in alive:
                self._schedule_reconnect(uid, "client tertutup atau crash")
            elif s.get("pid") and time.time() - s.get("since", 0) > STABLE_AFTER:
                self.retry.pop(uid, None)   # sudah stabil: hitungan percobaan diulang
        # 2) disconnect / kick yang terbaca di log Roblox
        for uid, reason in self.logs.poll():
            s = self.sessions.get(uid)
            if not s or not s.get("pid"):
                continue
            if roblox.is_permanent(reason):
                self.sessions.pop(uid, None)
                roblox.save_sessions(self.sessions)
                self.status.set(f"{s['name']} terputus permanen: {reason}. Tidak disambung ulang.")
                continue
            winapi.terminate(s["pid"])
            self._schedule_reconnect(uid, f"terputus ({reason or 'tanpa alasan'})")
        # 3) jalankan sambung ulang yang sudah waktunya (satu per satu)
        if self.busy or not self.settings.get("auto_reconnect"):
            return
        for uid, r in sorted(self.retry.items(), key=lambda kv: kv[1].get("at", 0)):
            s = self.sessions.get(uid)
            acc = next((a for a in self.accounts if a["id"] == uid), None)
            if not s or not acc:
                self.retry.pop(uid, None)
                continue
            if s.get("pid") is None and time.time() >= r.get("at", 0):
                self.busy = True
                self._run_bg(self._launch_bg, [acc], s["target"], True)
                break

    # ---------------------------------------------------------------- anti-AFK
    def _anti_afk_due(self):
        if not self.settings.get("anti_afk") or self.afk_running or self.busy:
            return
        every = max(1, int(self.settings.get("anti_afk_minutes", 10))) * 60
        overdue = time.time() - self.last_afk - every
        # tunggu Anda berhenti mengetik/klik (maks. 60 detik) agar tidak mengganggu
        if overdue >= 0 and (winapi.idle_seconds() >= 3 or overdue > 60):
            self._run_anti_afk()

    def _ask_key_permission(self):
        """macOS: menekan tombol di aplikasi lain butuh izin Accessibility."""
        if messagebox.askyesno(
                "Izin anti-AFK", "Anti-AFK butuh izin Accessibility supaya bisa menekan tombol di Roblox.\n\n"
                "Buka pengaturannya sekarang? Aktifkan Terminal (atau Python) di daftar itu, "
                "lalu tutup dan buka lagi MultiRBX."):
            winapi.request_key_permission()

    def _run_anti_afk(self):
        self.afk_running = True
        self.last_afk = time.time()
        keys = winapi.AFK_KEYS.get(self.settings.get("anti_afk_key"), winapi.AFK_KEYS["Spasi (lompat)"])
        self._run_bg(self._anti_afk_bg, keys)

    def _anti_afk_bg(self, keys):
        user_busy = winapi.idle_seconds() < 60
        front = winapi.foreground_window()
        results = []
        for pid in winapi.list_pids():
            if user_busy and winapi.main_window(pid) == front:
                results.append("ok")  # sedang Anda mainkan sendiri: tidak perlu
                continue
            results.append(winapi.anti_afk_tap(pid, keys))
        ok = results.count("ok")
        blocked = results.count("blocked")
        msg = f"Anti-AFK {time.strftime('%H:%M')}: {ok} client aktif"
        if blocked:
            msg += f", {blocked} gagal ({winapi.AFK_BLOCKED_HINT})"
        self.events.put(("afk_done", msg))

    # ---------------------------------------------------------------- RAM
    def _ram_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        self.sys_var = tk.StringVar()
        ttk.Label(f, textvariable=self.sys_var, font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=4, sticky="w")

        cols = ("pid", "acc", "mode", "ram", "commit", "cap", "disk")
        self.proc_tree = ttk.Treeview(f, columns=cols, show="headings", selectmode="extended")
        for c, text, w in zip(cols, ("PID", "Akun", "Jendela", "RAM fisik (MB)", "Total (MB)",
                                     "Kunci", "Baca disk/dtk"),
                              (60, 140, 115, 100, 85, 70, 95)):
            self.proc_tree.heading(c, text=text)
            self.proc_tree.column(c, width=w, anchor="w")
        self.proc_tree.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=6)

        bar = ttk.Frame(f)
        bar.grid(row=2, column=0, columnspan=4, sticky="w")
        if RAM_CONTROL:
            ttk.Button(bar, text="🧹 Kurangi RAM sekarang", command=lambda: self._trim(manual=True)).pack(side="left")
        ttk.Button(bar, text="🌙 Jalankan di latar belakang", command=self._hide).pack(side="left", padx=4)
        ttk.Button(bar, text="Tampilkan jendela", command=self._show).pack(side="left")
        ttk.Button(bar, text="Tutup client", command=self._kill_selected).pack(side="left", padx=4)
        ttk.Label(f, foreground="gray", text="Tombol berlaku untuk client yang dipilih di tabel, "
                  "atau semua client jika tidak ada yang dipilih.").grid(row=3, column=0, columnspan=4, sticky="w")

        opt = ttk.LabelFrame(f, text="Otomatis", padding=6)
        opt.grid(row=4, column=0, columnspan=4, sticky="ew", pady=8)
        self.auto_trim = tk.BooleanVar(value=self.settings["auto_trim"])
        ttk.Checkbutton(opt, text="Kurangi RAM otomatis setiap", variable=self.auto_trim,
                        command=self._save_ram_opts).grid(row=0, column=0, sticky="w")
        self.trim_interval = tk.IntVar(value=self.settings["trim_interval"])
        ttk.Spinbox(opt, from_=15, to=3600, increment=15, width=6, textvariable=self.trim_interval,
                    command=self._save_ram_opts).grid(row=0, column=1, padx=4)
        ttk.Label(opt, text="detik").grid(row=0, column=2, sticky="w")
        ttk.Label(opt, text="Prioritas CPU client:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.priority = tk.StringVar(value=self.settings["priority"])
        cb = ttk.Combobox(opt, textvariable=self.priority, values=list(winapi.PRIORITY), state="readonly", width=16)
        cb.grid(row=1, column=1, columnspan=2, sticky="w", pady=(6, 0))
        cb.bind("<<ComboboxSelected>>", lambda _e: (self._save_ram_opts(), self._apply_priority()))

        ttk.Label(opt, text="🔒 Kunci RAM fisik per client:").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.cap_var = tk.IntVar(value=self.settings["ram_cap_mb"])
        sp = ttk.Spinbox(opt, from_=0, to=2000, increment=10, width=6, textvariable=self.cap_var,
                         command=self._save_ram_opts)
        sp.grid(row=2, column=1, padx=4, pady=(8, 0))
        sp.bind("<Return>", lambda _e: self._save_ram_opts())
        sp.bind("<FocusOut>", lambda _e: self._save_ram_opts())
        ttk.Label(opt, text="MB  (0 = mati)").grid(row=2, column=2, sticky="w", pady=(8, 0))
        self.probe_btn = ttk.Button(opt, text="🔍 Cari batas aman otomatis", command=self._toggle_probe)
        self.probe_btn.grid(row=2, column=3, padx=8, pady=(8, 0))
        self.cap_bg_var = tk.BooleanVar(value=self.settings["ram_cap_bg_only"])
        ttk.Checkbutton(opt, text="Kunci hanya client di latar belakang (yang terlihat dibiarkan bebas)",
                        variable=self.cap_bg_var, command=self._save_ram_opts).grid(row=3, column=0, columnspan=4, sticky="w")
        self.probe_var = tk.StringVar(value="Baca disk/dtk tinggi = batas terlalu rendah. "
                                            "Pengaman otomatis melonggarkan kunci jika client terlalu sering membaca disk.")
        ttk.Label(opt, textvariable=self.probe_var, foreground="gray", wraplength=740,
                  justify="left").grid(row=4, column=0, columnspan=4, sticky="w")

        if not RAM_CONTROL:  # sisakan prioritas CPU saja
            for w in opt.grid_slaves():
                if int(w.grid_info()["row"]) != 1:
                    w.grid_remove()
            self.proc_tree.configure(displaycolumns=("pid", "acc", "mode", "ram", "commit", "disk"))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        return f

    def _save_ram_opts(self):
        try:
            self.settings["trim_interval"] = max(15, int(self.trim_interval.get()))
        except (tk.TclError, ValueError):
            pass
        self.settings["auto_trim"] = bool(self.auto_trim.get())
        self.settings["priority"] = self.priority.get()
        try:
            cap = int(self.cap_var.get())
            self.settings["ram_cap_mb"] = 0 if cap <= 0 else max(30, cap)
        except (tk.TclError, ValueError):
            pass
        self.settings["ram_cap_bg_only"] = bool(self.cap_bg_var.get())
        self.ramcap.relax.clear()
        roblox.save_settings(self.settings)

    def _toggle_probe(self):
        if self.ramcap.prober:
            self.ramcap.prober = None
            self.probe_btn.config(text="🔍 Cari batas aman otomatis")
            self.probe_var.set("Pencarian dihentikan; kunci kembali ke pengaturan Anda.")
            return
        pids = winapi.list_pids()
        targets = [p for p in pids if p in self._hidden_pids(pids) or not self.settings["ram_cap_bg_only"]]
        if not targets:
            return messagebox.showinfo(
                "MultiRBX", "Belum ada client di latar belakang.\nJalankan akun AFK lalu klik "
                            "'🌙 Jalankan di latar belakang' dulu, baru cari batas aman.")
        if not messagebox.askyesno(
                "Cari batas aman", f"MultiRBX akan menurunkan kunci RAM {len(targets)} client sedikit demi sedikit "
                "sambil mengukur seberapa sering mereka membaca disk.\n\nButuh sekitar 10–20 menit. "
                "Biarkan akun tetap AFK selama pengukuran. Mulai?"):
            return
        self.ramcap.start_probe(targets, time.time())
        self.probe_btn.config(text="⏹ Hentikan pencarian")

    @staticmethod
    def _hidden_pids(pids):
        return {p for p in pids if not winapi.windows_of([p]) and winapi.hidden_count([p])}

    def _apply_priority(self, pids=None):
        cls = winapi.PRIORITY.get(self.priority.get())
        if cls is None:
            return
        for pid in pids if pids is not None else winapi.list_pids():
            winapi.set_priority(pid, cls)

    def _trim(self, manual=False):
        pids = winapi.list_pids()
        before = sum((winapi.memory_of(p) or (0, 0))[0] for p in pids)
        ok = sum(winapi.trim_memory(p) for p in pids)
        after = sum((winapi.memory_of(p) or (0, 0))[0] for p in pids)
        self.last_trim = time.time()
        if manual or ok:
            freed = max(0, before - after) / MB
            self.status.set(f"RAM dikurangi pada {ok}/{len(pids)} client: ±{freed:,.0f} MB dibebaskan "
                            f"({time.strftime('%H:%M:%S')}).")
        self._refresh_procs()

    def _target_pids(self):
        return [int(i) for i in self.proc_tree.selection()] or winapi.list_pids()

    def _hide(self):
        n = len(winapi.hide_windows(self._target_pids()))
        self.status.set(f"{n} jendela Roblox berjalan di latar belakang."
                        if n else "Tidak ada jendela Roblox yang terlihat.")
        self._refresh_procs()

    def _show(self):
        n = winapi.show_windows(self._target_pids())
        self.status.set(f"{n} jendela ditampilkan lagi." if IS_MAC else
                        f"{n} jendela dikembalikan ke taskbar (klik di taskbar untuk membukanya).")
        self._refresh_procs()

    def _kill_selected(self):
        pids = [int(i) for i in self.proc_tree.selection()]
        if not pids:
            return messagebox.showinfo("MultiRBX", "Pilih client di tabel dulu.")
        if messagebox.askyesno("Tutup client", f"Tutup paksa {len(pids)} client Roblox?\n"
                               "(Akun ini tidak akan disambung ulang otomatis.)"):
            for uid, s in list(self.sessions.items()):
                if s.get("pid") in pids:
                    self.sessions.pop(uid)
                    self.retry.pop(uid, None)
            roblox.save_sessions(self.sessions)
            for p in pids:
                winapi.terminate(p)
            self.after(500, self._refresh_procs)

    def _update_caps(self):
        """Terapkan kunci RAM + pengaman; jalan setiap 3 detik."""
        pids = winapi.list_pids()
        msgs = self.ramcap.tick(pids, self._hidden_pids(pids), int(self.settings.get("ram_cap_mb", 0)) if RAM_CONTROL else 0,
                                bool(self.settings.get("ram_cap_bg_only", True)), time.time())
        for m in msgs:
            if isinstance(m, tuple):  # ("probe_done", hasil)
                result = m[1]
                self.probe_btn.config(text="🔍 Cari batas aman otomatis")
                if result is None:
                    self.probe_var.set("Pencarian berhenti: tidak ada client di latar belakang.")
                elif result == 0:
                    self.probe_var.set("Hasil: PC ini sudah membaca disk berlebihan bahkan di batas tertinggi. "
                                       "Kunci RAM tidak disarankan; biarkan 0.")
                else:
                    self.settings["ram_cap_mb"] = result
                    self.cap_var.set(result)
                    roblox.save_settings(self.settings)
                    self.probe_var.set(f"Hasil: batas aman di PC ini ±{result} MB per client. "
                                       "Sudah diterapkan; pengaman tetap mengawasi.")
                self.status.set(self.probe_var.get())
            else:
                self.status.set(m)
        if self.ramcap.prober:
            self.probe_var.set(self.ramcap.prober.status(time.time()))

    def _refresh_procs(self):
        pids = winapi.list_pids()
        sel = set(self.proc_tree.selection())
        self.proc_tree.delete(*self.proc_tree.get_children())
        total = 0
        stats = self.ramcap.stats if self.ramcap.stats else winapi.process_stats(pids)
        for pid in pids:
            ram, commit, _, _ = stats.get(pid, (0, 0, 0, 0))
            total += ram
            if winapi.windows_of([pid]):
                mode = "Terlihat"
            elif winapi.hidden_count([pid]):
                mode = "🌙 Latar belakang"
            else:
                mode = "Memuat…"
            cap = self.ramcap.applied.get(pid, 0)
            disk = self.ramcap.rates.get(pid)
            self.proc_tree.insert("", "end", iid=str(pid), values=(
                pid, self.pid_owner.get(pid, "?"), mode, f"{ram / MB:,.0f}", f"{commit / MB:,.0f}",
                f"{cap} MB" if cap else "—", f"{disk[0]:.1f}" if disk else "…"))
        self.proc_tree.selection_set([i for i in sel if self.proc_tree.exists(i)])
        tot, avail, load = winapi.system_memory()
        self.sys_var.set(f"RAM PC: {(tot - avail) / MB / 1024:.1f} / {tot / MB / 1024:.1f} GB ({load}%)   •   "
                         f"{len(pids)} client Roblox memakai {total / MB:,.0f} MB RAM fisik")
        self.titled &= set(pids)
        for pid, name in self.pid_owner.items():  # beri nama jendela: "akun - Roblox"
            if pid not in self.titled and winapi.windows_of([pid]):
                winapi.set_window_title(pid, f"{name} - Roblox")
                self.titled.add(pid)
                if self.settings.get("background_after_launch"):
                    # beri waktu game selesai memuat sebelum disembunyikan
                    self.after(15000, lambda p=pid: self._hide_later(p))
                elif self.settings.get("minimize_after_launch"):
                    winapi.minimize_windows([pid])

    def _hide_later(self, pid):
        if pid in winapi.list_pids() and winapi.hide_windows([pid]):
            self.status.set(f"{self.pid_owner.get(pid, 'Client')} berjalan di latar belakang.")

    # ---------------------------------------------------------------- Pengaturan
    def _settings_tab(self, parent):
        f = ttk.Frame(parent, padding=12)
        ttk.Label(f, text="Jeda antar akun saat 'Main semua' (detik):").grid(row=0, column=0, sticky="w")
        self.delay_var = tk.IntVar(value=self.settings["launch_delay"])
        ttk.Spinbox(f, from_=3, to=120, width=6, textvariable=self.delay_var,
                    command=self._save_general).grid(row=0, column=1, sticky="w", padx=6)

        self.bg_var = tk.BooleanVar(value=self.settings["background_after_launch"])
        ttk.Checkbutton(f, text="🌙 Jalankan di latar belakang setelah masuk game "
                                + ("(seperti Cmd+H)" if IS_MAC else "(jendela disembunyikan, GPU hampir nol)"),
                        variable=self.bg_var, command=self._save_general).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.min_var = tk.BooleanVar(value=self.settings["minimize_after_launch"])
        ttk.Checkbutton(f, text="Jika tidak di latar belakang: minimize jendela setelah masuk",
                        variable=self.min_var, command=self._save_general).grid(row=2, column=0, columnspan=3, sticky="w")
        self.low_var = tk.BooleanVar(value=self.settings["low_graphics"])
        ttk.Checkbutton(f, text="Grafis paling rendah untuk semua client "
                                "(berlaku saat client dibuka; dimatikan = pengaturan lama kembali)",
                        variable=self.low_var, command=self._toggle_low_graphics).grid(row=3, column=0, columnspan=3, sticky="w", pady=6)

        ttk.Label(f, text="Batas FPS (pengaturan resmi Roblox):").grid(row=4, column=0, sticky="w")
        fps_now = self.settings["fps_cap"]
        self.fps_var = tk.StringVar(value=str(fps_now) if fps_now else "Tanpa batas")
        ttk.Combobox(f, textvariable=self.fps_var, state="readonly", width=11,
                     values=["Tanpa batas"] + [str(v) for v in roblox.FPS_CHOICES]).grid(row=4, column=1, sticky="w", padx=6)
        ttk.Button(f, text="Terapkan FPS", command=self._apply_fps).grid(row=4, column=2, sticky="w")

        afk = ttk.LabelFrame(f, text="Untuk AFK lama / RDP", padding=6)
        afk.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.afk_var = tk.BooleanVar(value=self.settings["anti_afk"])
        ttk.Checkbutton(afk, text="Anti-AFK: tekan tombol di setiap client tiap", variable=self.afk_var,
                        command=self._save_afk).grid(row=0, column=0, sticky="w")
        self.afk_min = tk.IntVar(value=self.settings["anti_afk_minutes"])
        ttk.Spinbox(afk, from_=1, to=18, width=4, textvariable=self.afk_min,
                    command=self._save_afk).grid(row=0, column=1, padx=4)
        ttk.Label(afk, text="menit (Roblox kick setelah ±20 menit)").grid(row=0, column=2, sticky="w")
        ttk.Label(afk, text="Tombol:").grid(row=1, column=0, sticky="e", pady=4)
        self.afk_key = tk.StringVar(value=self.settings["anti_afk_key"])
        kb = ttk.Combobox(afk, textvariable=self.afk_key, values=list(winapi.AFK_KEYS),
                          state="readonly", width=30)
        kb.grid(row=1, column=1, columnspan=2, sticky="w", padx=4)
        kb.bind("<<ComboboxSelected>>", lambda _e: self._save_afk())
        ttk.Button(afk, text="Tes sekarang", command=self._run_anti_afk).grid(row=1, column=3, padx=4)
        self.rc_var = tk.BooleanVar(value=self.settings["auto_reconnect"])
        ttk.Checkbutton(afk, text="Auto-reconnect: buka ulang akun yang crash, ter-disconnect atau ter-kick "
                                  "(ke game yang sama)", variable=self.rc_var,
                        command=self._save_afk).grid(row=2, column=0, columnspan=4, sticky="w")

        ttk.Separator(f).grid(row=6, column=0, columnspan=3, sticky="ew", pady=14)
        ttk.Label(f, wraplength=560, justify="left", text=(
            winapi.STORAGE_NOTE + "\n"
            f"Lokasi data: {roblox.APP_DIR}")).grid(row=7, column=0, columnspan=3, sticky="w")
        ttk.Button(f, text="Buka folder data", command=lambda: (os.makedirs(roblox.APP_DIR, exist_ok=True),
                                                                winapi.open_folder(roblox.APP_DIR))).grid(row=8, column=0, sticky="w", pady=6)
        return f

    def _save_general(self):
        try:
            self.settings["launch_delay"] = max(3, int(self.delay_var.get()))
        except (tk.TclError, ValueError):
            pass
        self.settings["minimize_after_launch"] = bool(self.min_var.get())
        self.settings["background_after_launch"] = bool(self.bg_var.get())
        roblox.save_settings(self.settings)

    def _toggle_low_graphics(self):
        on = bool(self.low_var.get())
        try:
            roblox.set_low_graphics(on)
        except OSError as e:
            self.low_var.set(not on)
            return messagebox.showerror("MultiRBX", str(e))
        self.settings["low_graphics"] = on
        roblox.save_settings(self.settings)
        self.status.set("Grafis rendah aktif untuk client berikutnya." if on else
                        "Pengaturan grafis Roblox dikembalikan seperti semula.")

    def _apply_fps(self):
        value = self.fps_var.get()
        fps = int(value) if value.isdigit() else 0
        self.settings["fps_cap"] = fps
        roblox.save_settings(self.settings)
        try:
            roblox.apply_fps_cap(fps)
        except OSError as e:
            return messagebox.showerror("MultiRBX", f"Gagal menulis pengaturan: {e}")
        self.status.set(f"Batas FPS {'dihapus' if fps == 0 else fps} untuk client yang dibuka berikutnya.")

    def _save_afk(self):
        try:
            self.settings["anti_afk_minutes"] = min(18, max(1, int(self.afk_min.get())))
        except (tk.TclError, ValueError):
            pass
        self.settings["anti_afk"] = bool(self.afk_var.get())
        self.settings["anti_afk_key"] = self.afk_key.get()
        self.settings["auto_reconnect"] = bool(self.rc_var.get())
        if not self.settings["auto_reconnect"]:
            self.retry.clear()
        roblox.save_settings(self.settings)

    # ---------------------------------------------------------------- loop
    def _run_bg(self, fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _pump(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "status":
                    self.status.set(data)
                elif kind == "error":
                    self.status.set(data)
                    messagebox.showerror("MultiRBX", data)
                elif kind == "add_account":
                    existing = next((a for a in self.accounts if a["id"] == data["id"]), None)
                    if existing:
                        existing.update(cookie=data["cookie"], displayName=data["displayName"])
                        self.status.set(f"Cookie {data['name']} diperbarui.")
                    else:
                        self.accounts.append(data)
                        self.status.set(f"Akun {data['name']} ditambahkan.")
                    self._save()
                    self._refresh_accounts()
                elif kind == "checked":
                    total, bad = data
                    self._save()
                    self._refresh_accounts()
                    if bad:
                        messagebox.showwarning("Cek cookie", "Bermasalah:\n" + "\n".join(bad))
                    self.status.set(f"{total - len(bad)}/{total} akun valid.")
                elif kind == "launched":
                    acc, target, pid, error, permanent = data
                    uid = acc["id"]
                    if pid:
                        self.sessions[uid] = {"pid": pid, "name": acc["name"],
                                              "target": target, "since": time.time()}
                        roblox.save_sessions(self.sessions)
                        self._apply_priority([pid])
                    elif permanent:
                        self.sessions.pop(uid, None)
                        self.retry.pop(uid, None)
                        roblox.save_sessions(self.sessions)
                        self.status.set(f"{acc['name']}: {error} Tambahkan cookie baru.")
                    else:
                        self.sessions.setdefault(uid, {"pid": None, "name": acc["name"],
                                                       "target": target, "since": 0})
                        self._schedule_reconnect(uid, f"gagal masuk: {error}")
                elif kind == "launch_done":
                    self.busy = False
                    if not self.retry:
                        self.status.set(f"Selesai meluncurkan {data} akun.")
                elif kind == "afk_done":
                    self.afk_running = False
                    self.status.set(data)
        except queue.Empty:
            pass
        self.after(200, self._pump)

    def _tick(self):
        self._update_caps()
        self._refresh_procs()
        self._watch()
        self._anti_afk_due()
        if RAM_CONTROL and self.auto_trim.get() and time.time() - self.last_trim >= self.settings["trim_interval"]:
            self._trim()
        self.after(3000, self._tick)

    def _on_close(self):
        pids = winapi.list_pids()
        if pids and not messagebox.askyesno(
                "Keluar", "Client Roblox masih terbuka dan tetap berjalan.\n"
                          "Jendela di latar belakang akan ditampilkan lagi, dan fitur otomatis\n"
                          "(anti-AFK, auto-reconnect, hemat RAM) akan berhenti. Keluar?"):
            return
        winapi.show_windows(pids)  # jangan tinggalkan jendela tersembunyi tanpa cara membukanya
        self.ramcap.release_all()  # tanpa pengaman, kunci RAM tidak boleh tertinggal
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
