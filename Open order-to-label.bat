@echo off
rem Double-click this file on Windows to open the shipping desk.
cd /d "%~dp0"
py order_to_label.py %* || pause
