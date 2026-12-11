# Guía Rápida · Ejecutar en Cualquier PC (Windows o Linux)

Todos los scripts están en la carpeta `scripts/`.

## 1. Llevar el proyecto limpio a otra PC
Ejecuta:
```bash
python scripts/empaquetar_para_otra_pc.py
```
Genera `proyecto_portable.zip` (sin `.venv`, `__pycache__` ni `build/`), listo para descomprimir en cualquier PC.

---

## 2. Iniciar el servidor web Flask (crea `.venv` e instala todo solo)
- **Windows:** doble clic en `scripts\iniciar_servidor.bat`
  - Si es la primera vez en esa PC y el ESP32 no logra conectarse, haz clic derecho → *Ejecutar como administrador* en `scripts\abrir_puerto_8080_windows.bat`.
- **Linux / macOS:**
  ```bash
  chmod +x scripts/*.sh
  ./scripts/iniciar_servidor.sh
  ```
  - Si usas UFW en Linux: `sudo ufw allow 8080/tcp`.

---

## 3. Recompilar y flashear el ESP32 (`v5.5.6` o `v6.1.1`)
El script detecta automáticamente la carpeta de ESP-IDF correspondiente (`5.5.6` o `6.1.1`), ofrece actualizar Wi-Fi / IP del servidor en `main/secrets.h`, ejecuta `idf.py fullclean build` (inyectando el Commit Hash real de GitHub) y opcionalmente flashea con `idf.py flash monitor`:

- **Windows:**
  - Doble clic en `scripts\compilar_esp32.bat` (te pregunta si quieres `5.5.6` o `6.1.1`)
  - O directo por consola:
    ```powershell
    .\scripts\compilar_esp32.bat 5.5.6
    .\scripts\compilar_esp32.bat 6.1.1
    ```
- **Linux / macOS:**
  ```bash
  ./scripts/compilar_esp32.sh 5.5.6
  ./scripts/compilar_esp32.sh 6.1.1
  ```
