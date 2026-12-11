@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_ROOT=%%~fI"

echo ============================================================
echo   Compilar y Flashear Agente ESP32 (ESP-IDF 5.5.6 / 6.1.1)
echo ============================================================
echo.

:: 1. Elegir version (argumento o menu interactivo)
set "VER=%~1"
if "%VER%"=="" (
    echo Selecciona la version de ESP-IDF a compilar:
    echo   [1] ESP-IDF v5.5.6  ^(iot-integrity-agent-5.5.6^)
    echo   [2] ESP-IDF v6.1.1  ^(iot-integrity-agent-6.1.1^)
    echo.
    set /p "CHOICE=Elige 1 o 2: "
    if "!CHOICE!"=="1" set "VER=5.5.6"
    if "!CHOICE!"=="2" set "VER=6.1.1"
)

if not "%VER%"=="5.5.6" if not "%VER%"=="6.1.1" (
    echo [ERROR] Version invalida. Usa 5.5.6 o 6.1.1.
    pause
    exit /b 1
)

set "AGENT_DIR=%PROJECT_ROOT%\iot-integrity-agent-%VER%"
if not exist "%AGENT_DIR%\main\main.c" (
    echo [ERROR] No se encontro el proyecto en "%AGENT_DIR%".
    pause
    exit /b 1
)

echo.
echo [OK] Proyecto seleccionado: %AGENT_DIR%

:: 2. Buscar automaticamente la instalacion de ESP-IDF correspondiente
set "FOUND_IDF="

if defined IDF_PATH (
    echo "%IDF_PATH%" | findstr /i "%VER%" >nul
    if !errorlevel!==0 (
        if exist "%IDF_PATH%\export.bat" set "FOUND_IDF=%IDF_PATH%"
    )
)

for %%D in (
    "C:\Espressif\frameworks\esp-idf-v%VER%"
    "C:\Espressif\v%VER%\esp-idf"
    "C:\esp\v%VER%\esp-idf"
    "C:\esp\esp-idf-v%VER%"
    "%USERPROFILE%\esp\v%VER%\esp-idf"
    "%USERPROFILE%\esp\esp-idf-v%VER%"
    "%USERPROFILE%\.espressif\frameworks\esp-idf-v%VER%"
    "%USERPROFILE%\.espressif\v%VER%\esp-idf"
) do (
    if not defined FOUND_IDF (
        if exist "%%~D\export.bat" set "FOUND_IDF=%%~D"
    )
)

if not defined FOUND_IDF (
    echo.
    echo [INFO] No se detecto automaticamente ESP-IDF v%VER% en rutas comunes.
    echo        Ejemplo: C:\Espressif\frameworks\esp-idf-v%VER%  o  C:\esp\v%VER%\esp-idf
    set /p "FOUND_IDF=Ingresa la ruta a la carpeta de ESP-IDF v%VER% (donde esta export.bat): "
)

set "FOUND_IDF=%FOUND_IDF:"=%"
if not exist "%FOUND_IDF%\export.bat" (
    echo [ERROR] No se encontro "%FOUND_IDF%\export.bat".
    echo         Asegurate de tener instalado ESP-IDF v%VER% en esta PC.
    pause
    exit /b 1
)

echo [OK] ESP-IDF v%VER% encontrado en: %FOUND_IDF%

:: 3. Opcion rapida para actualizar Wi-Fi o IP del servidor en main\secrets.h
set "SECRETS_FILE=%AGENT_DIR%\main\secrets.h"
if exist "%SECRETS_FILE%" (
    echo.
    echo Configuracion actual en main\secrets.h:
    type "%SECRETS_FILE%"
    echo.
    set /p "EDIT_SECRETS=Deseas actualizar Wi-Fi o la IP del servidor antes de compilar? [s/N]: "
    if /i "!EDIT_SECRETS!"=="s" (
        python "%SCRIPT_DIR%actualizar_secrets.py" "%SECRETS_FILE%"
    )
)

:: 4. Cargar entorno ESP-IDF y compilar limpio
echo.
echo [1/3] Cargando entorno ESP-IDF v%VER%...
set "IDF_PATH=%FOUND_IDF%"
call "%FOUND_IDF%\export.bat"
if errorlevel 1 (
    echo [ERROR] Fallo al cargar "%FOUND_IDF%\export.bat".
    pause
    exit /b 1
)

cd /d "%AGENT_DIR%"

echo.
echo [2/3] Limpiando compilacion previa (idf.py fullclean)...
call idf.py fullclean

echo.
echo [3/3] Compilando firmware para ESP-IDF v%VER% (idf.py build)...
call idf.py build
if errorlevel 1 (
    echo.
    echo [ERROR] La compilacion fallo. Revisa los mensajes anteriores.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   [OK] Compilacion completada correctamente (ESP-IDF v%VER%)
echo ============================================================
echo.

set /p "DO_FLASH=Deseas flashear al ESP32 y abrir monitor ahora? [S/n]: "
if /i "%DO_FLASH%"=="n" (
    echo Listo. Puedes flashear luego con: idf.py flash monitor
    pause
    exit /b 0
)

set /p "COM_PORT=Puerto COM del ESP32 (ej. COM3, o Enter para deteccion automatica): "
if "%COM_PORT%"=="" (
    call idf.py flash monitor
) else (
    call idf.py -p "%COM_PORT%" flash monitor
)

pause
