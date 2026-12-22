"""Kunci RAM per client Roblox, pencari batas aman, dan pengaman otomatis.

Istilah:
  hard fault/s  = berapa kali per detik memori harus DIBACA DARI DISK (pagefile).
                  Ini yang membuat lag; angka tinggi = batas terlalu rendah.
  fault/s       = semua page fault (termasuk yang ringan dari daftar standby di RAM).
                  Sangat tinggi = CPU sibuk memindah memori.
"""
import sys

if sys.platform == "darwin":
    import macapi as winapi
else:
    import winapi

GUARD_HARD_PER_SEC = 50      # client terkunci yang membaca disk lebih dari ini...
GUARD_TICKS = 10             # ...selama 10 pemeriksaan berturut-turut (±30 dtk) dilonggarkan
GUARD_RELAX_MB = 50
COMMIT_LOW = 512 << 20       # sisa RAM+pagefile di bawah ini: semua kunci dilepas
COMMIT_OK = 1024 << 20


class Prober:
    """Turunkan batas 50 MB demi 50 MB sambil mengukur fault, berhenti sebelum 'thrashing'."""
    STEP = 50
    FLOOR = 50
    BASELINE_SEC = 60
    SETTLE_SEC = 45
    MEASURE_SEC = 60

    def __init__(self, start_cap, now):
        self.start_cap = max(self.FLOOR, (int(start_cap) // self.STEP) * self.STEP)
        self.phase = "baseline"
        self.t0 = now
        self.cap = 0
        self.samples = []
        self.base = (0.0, 0.0)
        self.last_good = None
        self.result = None
        self.last = (0.0, 0.0)

    @staticmethod
    def _mean(samples):
        if not samples:
            return 0.0, 0.0
        return (sum(s[0] for s in samples) / len(samples), sum(s[1] for s in samples) / len(samples))

    def too_much(self, hard, faults):
        bh, bf = self.base
        return hard > max(8.0, 3 * bh) or faults > max(3000.0, 5 * bf)

    def feed(self, now, hard, faults):
        """Satu sampel (rata-rata per client). Mengembalikan True jika sudah selesai."""
        if self.result is not None:
            return True
        self.last = (hard, faults)
        elapsed = now - self.t0
        if self.phase == "baseline":
            self.samples.append((hard, faults))
            if elapsed >= self.BASELINE_SEC:
                self.base = self._mean(self.samples)
                self._next_step(now, self.start_cap)
        elif self.phase == "settle":
            if elapsed >= self.SETTLE_SEC:
                self.phase, self.t0, self.samples = "measure", now, []
        elif self.phase == "measure":
            self.samples.append((hard, faults))
            if elapsed >= self.MEASURE_SEC:
                h, f = self._mean(self.samples)
                if self.too_much(h, f):
                    self.result = self.last_good or 0
                elif self.cap - self.STEP < self.FLOOR:
                    self.result = self.cap
                else:
                    self.last_good = self.cap
                    self._next_step(now, self.cap - self.STEP)
        return self.result is not None

    def _next_step(self, now, cap):
        self.cap, self.phase, self.t0, self.samples = cap, "settle", now, []

    def status(self, now):
        h, f = self.last
        left = {"baseline": self.BASELINE_SEC, "settle": self.SETTLE_SEC,
                "measure": self.MEASURE_SEC}.get(self.phase, 0) - (now - self.t0)
        word = {"baseline": "mengukur tanpa kunci", "settle": f"mencoba {self.cap} MB, menunggu stabil",
                "measure": f"mengukur {self.cap} MB"}.get(self.phase, "")
        good = f"; aman terakhir {self.last_good} MB" if self.last_good else ""
        return f"Mencari batas aman: {word} ({max(0, int(left))} dtk){good}. Baca disk {h:.1f}/dtk, fault {f:.0f}/dtk."


class RamCap:
    def __init__(self, api=winapi):
        self.api = api
        self.applied = {}     # pid -> MB yang sedang dikunci (0 = bebas)
        self.relax = {}       # pid -> MB tambahan dari pengaman
        self.hot = {}         # pid -> berapa pemeriksaan berturut-turut membaca disk berlebihan
        self.prev = {}        # pid -> (waktu, hard, faults)
        self.stats = {}       # pid -> (ram_fisik, commit, hard, faults)
        self.rates = {}       # pid -> (hard/dtk, fault/dtk)
        self.suspended = False
        self.prober = None

    def sample(self, pids, now):
        self.stats = self.api.process_stats(pids)
        rates = {}
        for pid, (_, _, hard, faults) in self.stats.items():
            p = self.prev.get(pid)
            if p and now > p[0]:
                dt = now - p[0]
                rates[pid] = (max(0, hard - p[1]) / dt, max(0, faults - p[2]) / dt)
            self.prev[pid] = (now, hard, faults)
        self.rates = rates
        for pid in list(self.prev):
            if pid not in self.stats:
                self.prev.pop(pid, None)
                self.applied.pop(pid, None)
                self.relax.pop(pid, None)
                self.hot.pop(pid, None)

    def start_probe(self, targets, now):
        start = max((self.stats.get(p, (0,))[0] >> 20 for p in targets), default=300)
        self.prober = Prober(min(400, max(100, start)), now)

    def tick(self, pids, hidden, cap_mb, bg_only, now):
        """Terapkan kunci yang diinginkan. Mengembalikan daftar pesan untuk status bar."""
        msgs = []
        self.sample(pids, now)
        avail = self.api.commit_available()
        if not self.suspended and avail < COMMIT_LOW:
            self.suspended = True
            msgs.append("Sisa RAM + pagefile hampir habis: semua kunci RAM dilepas sementara.")
        elif self.suspended and avail > COMMIT_OK:
            self.suspended = False

        targets = [p for p in pids if p in hidden or not bg_only]
        if self.prober:
            rs = [self.rates[p] for p in targets if p in self.rates]
            if rs:
                done = self.prober.feed(now, sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs))
                if done:
                    msgs.append(("probe_done", self.prober.result))
                    self.prober = None
            elif not targets:
                msgs.append(("probe_done", None))
                self.prober = None

        for pid in pids:
            if self.suspended:
                want = 0
            elif self.prober:
                want = self.prober.cap if pid in targets else 0
            else:
                want = cap_mb if (cap_mb > 0 and pid in targets) else 0
            if want and not self.prober:
                want += self.relax.get(pid, 0)
                hard = self.rates.get(pid, (0, 0))[0]
                self.hot[pid] = self.hot.get(pid, 0) + 1 if hard > GUARD_HARD_PER_SEC else 0
                if self.hot[pid] >= GUARD_TICKS:
                    self.relax[pid] = self.relax.get(pid, 0) + GUARD_RELAX_MB
                    self.hot[pid] = 0
                    want += GUARD_RELAX_MB
                    msgs.append(f"Client {pid} terlalu sering membaca disk: kuncinya dilonggarkan ke {want} MB.")
            if self.applied.get(pid, 0) != want:
                if self.api.set_ram_cap(pid, want):
                    self.applied[pid] = want
        return msgs

    def release_all(self):
        for pid, mb in list(self.applied.items()):
            if mb:
                self.api.set_ram_cap(pid, 0)
        self.applied.clear()
