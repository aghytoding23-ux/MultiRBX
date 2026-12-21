@echo off
rem Untuk RDP/VPS: jalankan INI (klik kanan > Run as administrator) sebagai ganti
rem menutup jendela Remote Desktop. Sesi dipindah ke "console", jadi Windows tetap
rem menganggap layar aktif: anti-AFK MultiRBX tetap bisa menekan tombol, dan
rem Roblox tetap berjalan. Koneksi RDP Anda akan terputus - itu normal.
rem Untuk masuk lagi, cukup sambungkan RDP seperti biasa.

net session >nul 2>&1
if errorlevel 1 (
  echo Klik kanan file ini lalu pilih "Run as administrator".
  pause
  exit /b 1
)
for /f "skip=1 tokens=3" %%s in ('query user %USERNAME%') do (
  %windir%\System32\tscon.exe %%s /dest:console
)
