@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_ROOT=%%~fI"
set "SERVER_DIR=%PROJECT_ROOT%\iot-management"

echo ============================================================
echo   Monitor IoT ESP-IDF - Inicio Automatico del Servidor
echo ============================================================
echo.

if not exist "%SERVER_DIR%\app.py" (
    echo [ERROR] No se encontro "%SERVER_DIR%\app.py".
    pause
    exit /b 1
)

:: 1. Detectar Python
set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    python --version >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=python"
)
if not defined PY_CMD (
    where py >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] Python 3 no esta instalado o no esta en el PATH.
    echo Descargalo desde https://www.python.org/downloads/ y marca "Add Python to PATH".
    pause
    exit /b 1
)

echo [OK] Python detectado:
%PY_CMD% --version

cd /d "%SERVER_DIR%"

:: 2. Verificar si .venv existe y es valido para Windows (si viene de Linux se recrea)
set "RECREATE_VENV=0"
if not exist "%SERVER_DIR%\.venv\Scripts\python.exe" (
    set "RECREATE_VENV=1"
) else (
    "%SERVER_DIR%\.venv\Scripts\python.exe" --version >nul 2>&1
    if errorlevel 1 set "RECREATE_VENV=1"
)

if "%RECREATE_VENV%"=="1" (
    if exist "%SERVER_DIR%\.venv" (
        echo [INFO] Eliminando entorno virtual anterior incompatible...
        rmdir /s /q "%SERVER_DIR%\.venv"
    )
    echo [1/3] Creando entorno virtual .venv para esta PC...
    %PY_CMD% -m venv "%SERVER_DIR%\.venv"
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)

set "VENV_PY=%SERVER_DIR%\.venv\Scripts\python.exe"

echo [2/3] Verificando e instalando dependencias Python...
"%VENV_PY%" -m pip install --upgrade pip --quiet
"%VENV_PY%" -m pip install -r "%SERVER_DIR%\requirements.txt" --quiet
if errorlevel 1 (
    echo [ERROR] Fallo la instalacion de dependencias. Verifica tu conexion a internet.
    pause
    exit /b 1
)

echo.
echo [3/3] Iniciando servidor Flask en el puerto 8080...
echo       Panel web: http://127.0.0.1:8080/
echo       Nota: Si el ESP32 no logra conectarse, ejecuta abrir_puerto_8080_windows.bat como Administrador.
echo.

start "" "http://127.0.0.1:8080/"
"%VENV_PY%" "%SERVER_DIR%\app.py"

pause
