@echo off
cd /d "%~dp0"
set PY=py
where py >nul 2>nul || set PY=python
%PY% -m pip install -U imageio-ffmpeg tkinterdnd2 send2trash keyring pyinstaller "yt-dlp[default]" || goto fallo
%PY% -m PyInstaller --noconfirm --onefile --windowed --collect-all imageio_ffmpeg --collect-all tkinterdnd2 --hidden-import send2trash --collect-all keyring --collect-all yt_dlp --name "DiSoda Season Creator" disoda.py || goto fallo
echo.
echo Listo: tu programa esta en la carpeta dist
pause
exit /b
:fallo
echo Algo fallo. Revisa que Python este instalado y marcado en el PATH.
pause
