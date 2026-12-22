#!/bin/bash
# Klik dua kali di Finder untuk membuka MultiRBX di macOS.
cd "$(dirname "$0")" || exit 1
for py in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
          /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if [ -x "$py" ] && "$py" -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 9) or tkinter.TkVersion < 8.6)' 2>/dev/null; then
        exec "$py" app.py
    fi
done
echo "Python 3 (dengan Tk 8.6+) belum terpasang."
echo "Instal dari https://www.python.org/downloads/macos/ lalu buka file ini lagi."
read -r -p "Tekan Enter untuk menutup."
