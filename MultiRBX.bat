@echo off
cd /d "%~dp0"
start "" pyw app.py || start "" py app.py
