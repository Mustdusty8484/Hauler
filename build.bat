@echo off
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --windowed --name Hauler --collect-all customtkinter --add-data "plugin/Hauler.plugin.lua;plugin" gui.py
echo.
echo Built dist\Hauler.exe
echo To build the installer, install Inno Setup 6 and run: ISCC installer\hauler.iss
pause
