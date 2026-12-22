# MultiRBX — Multi Akun Roblox + Hemat RAM

[![Tes](https://github.com/aghytoding23-ux/MultiRBX/actions/workflows/test.yml/badge.svg)](https://github.com/aghytoding23-ux/MultiRBX/actions/workflows/test.yml)

> 🍎 **Baru: versi macOS (eksperimental) sudah tersedia.** [Cara memasang di Mac](#macos-eksperimental)

Aplikasi kecil untuk **Windows** dan **macOS (eksperimental, [lihat di bawah](#macos-eksperimental))** (Python murni, tanpa library tambahan) untuk menjalankan banyak akun Roblox dengan ringan:

- **Membuka banyak Roblox sekaligus** (multi-instance), bahkan jika satu Roblox sudah terbuka dari website.
- **Menyimpan banyak akun** (lewat cookie `.ROBLOSECURITY`) dan meluncurkannya ke game, server tertentu (Job ID), atau private server.
- **🌙 Mode latar belakang:** jendela Roblox disembunyikan dan berhenti menggambar layar, sehingga GPU hampir nol. Game tetap berjalan.
- **Anti-AFK:** setiap N menit, menekan tombol di setiap client supaya tidak di-kick karena diam ±20 menit. Ini juga berlaku untuk jendela yang disembunyikan.
- **Auto-reconnect:** akun yang crash, ter-disconnect, atau ter-kick dibuka ulang otomatis ke game yang sama, tanpa batas percobaan. Jedanya 10 dtk, 30 dtk, 1, 2, 5 menit, lalu setiap 10 menit.
- **Mengurangi RAM** setiap client, secara manual atau otomatis.
- **🔒 Kunci RAM per client:** batas keras RAM fisik untuk client di latar belakang, dengan **pencari batas aman otomatis** dan pengaman yang melonggarkan kunci jika client terlalu sering membaca disk.
- **Grafis paling rendah**, **batas FPS** (pengaturan resmi Roblox), dan **prioritas CPU rendah**.
- **Nama jendela** sesuai akunnya ("namaakun - Roblox").

## Menjalankan
Butuh [Python 3 untuk Windows](https://www.python.org/downloads/). Saat instalasi, centang **"Add Python to PATH"**. Setelah itu, klik dua kali **`MultiRBX.bat`**, atau jalankan:

```powershell
py app.py
```

Tes bagian inti (tidak butuh akun atau Roblox):

```powershell
py test_core.py
```

## Cara pakai
1. **Akun → + Tambah akun (cookie):** tempel cookie `.ROBLOSECURITY`.
   - Ambil dari jendela Incognito: roblox.com → login → F12 → Application → Cookies → `.ROBLOSECURITY` → klik dua kali Value → Ctrl+A, Ctrl+C.
   - Setelah itu, tutup jendela Incognito tanpa klik Log Out.
2. Isi kolom **Game** dengan Place ID atau link game, misalnya `https://www.roblox.com/games/16732694052/Fisch`.
   - Server tertentu: `16732694052 <job-id>`.
   - Private server: link yang berisi `?privateServerLinkCode=...`.
3. Pilih akun, lalu klik **▶ Main (terpilih)** atau **▶▶ Main semua**.
4. Tab **RAM & Client** menampilkan setiap client. Dari sana Anda bisa mengurangi RAM, menjalankan atau menyembunyikan jendela di latar belakang, atau menampilkannya lagi.
5. Tab **Pengaturan** berisi anti-AFK, auto-reconnect, grafis rendah, dan batas FPS.

### Catatan anti-AFK & auto-reconnect
- Roblox hanya menghitung input sungguhan, jadi anti-AFK membawa jendela ke depan sesaat dalam keadaan tak terlihat, menekan tombol, lalu mengembalikan fokus ke jendela Anda. Kalau Anda sedang mengetik atau mengklik, anti-AFK menunggu sampai Anda diam (maksimal 60 detik).
- Tombol default **Panah Kiri+Kanan** hanya memutar kamera, lalu kamera kembali ke posisi semula. Karakter tidak berpindah.
- Untuk menutup akun tanpa disambung ulang, pakai tombol **Tutup client** di MultiRBX. Kalau Roblox ditutup lewat tombol ✕-nya sendiri, akun itu dianggap crash dan dibuka lagi.
- Ban, atau akun yang dibuka di perangkat lain, **tidak** disambung ulang. Begitu juga cookie yang sudah kedaluwarsa.

## macOS (eksperimental)
Versi Mac diuji otomatis di macOS 15 memakai Roblox tiruan (dua client sekaligus, sembunyikan jendela, anti-AFK, Keychain). **Belum diuji dengan Roblox dan akun sungguhan**, jadi mulailah dari satu atau dua akun. Laporkan masalah lewat Issues.

**Memasang:**
1. Instal Roblox dari roblox.com, lalu buka sekali.
2. Instal Python 3 dari [python.org](https://www.python.org/downloads/macos/). Python bawaan macOS tidak cocok karena Tk-nya terlalu lama.
3. Unduh proyek ini (**Code → Download ZIP**), ekstrak, lalu klik dua kali **`MultiRBX.command`**.
4. Kalau macOS memblokirnya: **System Settings → Privacy & Security → Open Anyway**. Alternatifnya, buka Terminal, ketik `cd ` lalu seret foldernya ke Terminal, tekan Enter, dan jalankan `python3 app.py`.
5. Untuk anti-AFK, aktifkan **Terminal** di **Privacy & Security → Accessibility**, lalu buka ulang MultiRBX.
6. Kalau muncul permintaan Keychain, pilih **Always Allow**. Di situlah data akun disimpan.

**Bedanya dengan Windows:**
| Fitur | macOS |
|---|---|
| Multi akun, auto-reconnect, grafis rendah, batas FPS | Ada. Setiap akun punya folder profil sendiri supaya login tidak tertukar |
| Kurangi RAM dan Kunci RAM | **Tidak ada.** macOS tidak menyediakan cara resmi untuk membatasi RAM aplikasi lain |
| Latar belakang | Seperti Cmd+H. Belum tentu mengurangi beban GPU, jadi bawaannya mati |
| Anti-AFK | Ada, tetapi jendela Roblox muncul sekejap di depan |
| Nama jendela sesuai akun | Tidak ada. Lihat tab **RAM & Client** |

- Selama MultiRBX terbuka, Mac tidak tidur sendiri. Menutup layar MacBook tetap bisa memutus semua akun.
- Folder profil di `~/Library/Application Support/MultiRBX/Profiles` berisi login Roblox. Jangan dibagikan. Folder itu tidak terhapus saat akun dihapus dari daftar.
- Tes (butuh Xcode Command Line Tools): `python3 test_mac.py`.
- Cara membuka banyak client mengikuti proyek berlisensi MIT [decypted/roblox-macos-multi-instance](https://github.com/decypted/roblox-macos-multi-instance).

## Di RDP / VPS
- Kalau Anda menutup jendela Remote Desktop, Windows menganggap layar mati dan anti-AFK tidak bisa menekan tombol.
- Solusinya, jalankan **`tetap-aktif-rdp.bat`** (klik kanan → *Run as administrator*) **sebagai ganti** menutup RDP. Koneksi RDP akan terputus, tetapi sesinya tetap aktif. Untuk masuk lagi, sambungkan RDP seperti biasa.
- Jangan pilih **Sign out**, karena semua Roblox akan ikut tertutup.
- VPS tanpa GPU sangat terbantu oleh **mode latar belakang + grafis paling rendah**.

## Seberapa besar RAM yang dihemat?
"Kurangi RAM" memakai `EmptyWorkingSet`, yang memindahkan memori Roblox ke pagefile. Angkanya turun drastis sesaat, lalu naik lagi sebatas yang benar-benar dipakai game.

Contoh pengukuran di Fisch: 537 MB → 80 MB, lalu kembali ke sekitar 550 MB dalam 15 detik. Untuk akun AFK, kombinasi latar belakang, grafis rendah, dan trim otomatis memberi hasil terbaik.

### 🔒 Kunci RAM
Kunci RAM memakai `SetProcessWorkingSetSizeEx` dengan batas keras: Windows tidak memberi client lebih dari N MB RAM fisik, selamanya. Roblox tidak dimodifikasi.

- **Total memori game tidak berkurang.** Kolom *Total (MB)* tetap sekitar 500 MB; sisanya dititipkan di daftar standby atau pagefile. Pastikan pagefile cukup besar.
- **Batas terlalu rendah = lag.** Kolom *Baca disk/dtk* menunjukkan seberapa sering client harus membaca memori dari disk. Angka tinggi terus-menerus berarti batasnya terlalu rendah.
- **🔍 Cari batas aman otomatis:** menurunkan kunci 50 MB demi 50 MB (mulai dari pemakaian sekarang, maksimal 400 MB), mengukur baca disk tiap langkah, lalu memilih batas terendah yang belum membuat client "thrashing". Butuh 10–20 menit; biarkan akun AFK selama pengukuran.
- **Pengaman otomatis:** client yang membaca disk >50×/dtk selama ±30 detik dilonggarkan 50 MB. Jika sisa RAM + pagefile hampir habis, semua kunci dilepas sementara. Kunci juga dilepas saat jendela ditampilkan (bawaan) dan saat MultiRBX ditutup.
- Paling cocok di SSD. Di HDD, gunakan batas yang lebih longgar.

## Keamanan
- Di Mac, cookie disimpan di **Keychain**. Di Windows, cookie disimpan terenkripsi dengan **Windows DPAPI** di `%APPDATA%\MultiRBX\accounts.dat`, **di luar folder proyek ini**. File itu hanya bisa dibuka oleh user Windows yang sama di PC yang sama.
- Aplikasi hanya terhubung ke server resmi Roblox. Tidak ada server lain dan tidak ada telemetri.
- **Jangan pernah** memberikan cookie atau file `accounts.dat` ke siapa pun.
- Memakai banyak akun atau AFK otomatis bisa melanggar aturan Roblox atau game. Risiko akun ada di Anda.

## Isi folder
| File | Isi |
|---|---|
| `app.py` | Tampilan (tkinter): tab Akun, RAM & Client, Pengaturan; auto-reconnect & jadwal anti-AFK |
| `roblox.py` | Akun, cek cookie, auth ticket, peluncuran, sesi, pembaca log disconnect, grafis/FPS |
| `ramcap.py` | Kunci RAM per client, pencari batas aman, pengaman otomatis |
| `winapi.py` | Win32: multi-instance, proses, trim RAM, kunci RAM, statistik page fault, prioritas, jendela latar belakang, input anti-AFK, DPAPI |
| `macapi.py`, `MultiRBX.command`, `test_mac.py` | Versi macOS: lapisan sistem, peluncur, dan tesnya |
| `tetap-aktif-rdp.bat` | Menjaga sesi RDP tetap aktif setelah diputus |
| `test_core.py` | Tes bagian inti |
