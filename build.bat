@echo off
cd /d "%~dp0"
echo === Building Seasons Desktop ===
rem Clean virtual env: the global Python (torch, polars, ...) breaks PyInstaller and bloats the exe
if not exist .venv\Scripts\python.exe py -m venv .venv || goto :err
set PY=.venv\Scripts\python.exe
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt pyinstaller || goto :err
set ICON=
"%PY%" make_icon.py && if exist icon.ico set ICON=--icon icon.ico
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name SeasonsDesktop %ICON% --add-data "remote/static;remote/static" --collect-submodules uvicorn --collect-submodules websockets --collect-submodules anyio --collect-submodules h11 --collect-submodules fastapi --collect-submodules starlette --collect-submodules mutagen --collect-submodules astral --collect-all soundfile --hidden-import uvicorn.logging --hidden-import uvicorn.loops --hidden-import uvicorn.loops.auto --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols --hidden-import uvicorn.protocols.http --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.protocols.websockets --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.protocols.websockets.websockets_impl --hidden-import uvicorn.lifespan --hidden-import uvicorn.lifespan.on --hidden-import uvicorn.lifespan.off --hidden-import pypresence --hidden-import pynvml --hidden-import win32com.client --collect-submodules ui_modern --hidden-import pythoncom --hidden-import tinytuya main.py || goto :err
if errorlevel 1 goto :err
echo.
echo Checking the built exe (uvicorn hidden imports)...
start /wait "" dist\SeasonsDesktop.exe --selftest-remote
echo Exe ready: dist\SeasonsDesktop.exe
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if "%ISCC%"=="" (
  echo Inno Setup 6 not found - installer skipped. Get it from jrsoftware.org/isinfo.php
  goto :fin
)
"%PY%" print_version.py > version.tmp
set /p VER=<version.tmp
del version.tmp
if "%VER%"=="" (
  echo Could not read VERSION from version.py
  goto :err
)
"%ISCC%" /DMyAppVersion=%VER% installer.iss || goto :err
"%PY%" make_checksum.py installer_out\SeasonsDesktop-Setup-%VER%.exe
echo Installer ready: installer_out\SeasonsDesktop-Setup-%VER%.exe
:fin
pause
exit /b 0
:err
echo Build failed - see the messages above. Python 3.10-3.12 from python.org is required (tick "Add to PATH").
pause
