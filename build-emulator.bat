@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv-emu || exit /b 1
call .venv-emu\Scripts\activate.bat || exit /b 1
python -m pip install -r emulator-requirements.txt || exit /b 1
python -m unittest -v test_emulator || exit /b 1
python -m PyInstaller --onefile --windowed --name USB_Emulator --collect-all pyvirtualcam usb_emulator.py || exit /b 1
start "" /wait dist\USB_Emulator.exe --self-test
exit /b %errorlevel%
