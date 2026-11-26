@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Preparando el entorno de ObraControl...
    python -m venv .venv
    if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 goto error
echo.
echo ObraControl estara disponible en http://127.0.0.1:8000/
echo Para detenerlo, presiona Ctrl+C.
echo.
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
goto end
:error
echo.
echo Ocurrio un error al iniciar. Revisa los mensajes anteriores.
pause
:end
