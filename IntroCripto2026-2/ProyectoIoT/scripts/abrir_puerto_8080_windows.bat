@echo off
chcp 65001 >nul
echo ============================================================
echo   Abrir Puerto TCP 8080 en Firewall de Windows (ESP32 IoT)
echo ============================================================
echo.

net session >nul 2>&1
if not %errorlevel%==0 (
    echo [AVISO] Este script debe ejecutarse como Administrador.
    echo Haz clic derecho sobre este archivo y elige "Ejecutar como administrador".
    echo.
    pause
    exit /b 1
)

netsh advfirewall firewall delete rule name="IoT Monitor ESP-IDF 8080" >nul 2>&1
netsh advfirewall firewall add rule name="IoT Monitor ESP-IDF 8080" dir=in action=allow protocol=TCP localport=8080

if %errorlevel%==0 (
    echo [OK] Puerto TCP 8080 habilitado correctamente en el Firewall de Windows.
) else (
    echo [ERROR] No se pudo crear la regla en el Firewall.
)
echo.
pause
