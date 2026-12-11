# Monitor IoT ESP-IDF · Verificación de Hash y Vulnerabilidades

Aplicación web basada en **Flask** totalmente compatible con tu servidor anterior (`POST /iot/report` en el puerto `8080`) y tu código de **ESP32 (ESP-IDF)**.

## ¿Qué hace?

1. **Obtiene automáticamente desde GitHub (`espressif/esp-idf`)** la última versión oficial publicada, junto con su **hash SHA-256 del release** y su **hash Commit Git (SHA-1)**.
2. **Recibe cada reporte de tu ESP32** en `POST /iot/report` con el formato JSON exacto de tu dispositivo:
   ```json
   {
     "device_id": "ESP32-01",
     "firmware_version": "v5.3.1",
     "sha256": "..."
   }
   ```
3. **Compara automáticamente en tiempo real** cada reporte recibido contra la última versión de GitHub, indicando si el dispositivo está **`ACTUALIZADO`** o **`DESACTUALIZADO`** junto con la **fecha y hora exacta** de cada verificación (actualizando la página en vivo por SSE sin recargar).
4. **Detecta y lista vulnerabilidades reales** si el dispositivo está **`DESACTUALIZADO`**, consultando y combinando:
   - **GitHub Security Advisories** de `espressif/esp-idf`
   - **NIST NVD API v2.0** (CVEs de ESP-IDF con puntuación CVSS, severidad, componente afectado, versión parcheada y enlaces oficiales)

## Cómo ejecutar

```powershell
cd C:\Users\odob1\.gemini\antigravity\scratch\esp-idf-iot-monitor
python app.py
```

Luego abre en tu navegador:
- **Panel web:** `http://127.0.0.1:8080/`
- **Endpoint para el ESP32 (`MANAGEMENT_URL` en `secrets.h`):** `http://<IP-LOCAL-DE-TU-PC>:8080/iot/report`

> **Nota sobre `esp_partition_get_sha256` en tu ESP32:**
> En tu código actual del ESP32, `get_firmware_hash()` calcula el SHA-256 de la partición compilada del firmware, que será distinto al SHA-256 del paquete de GitHub.
> - En el modo **"Hash GitHub (Estricto)"** (predeterminado), el sistema compara el hash recibido directamente contra el hash oficial publicado en GitHub.
> - En el modo **"Versión ESP-IDF + Hash"**, el sistema también valida si `firmware_version` (por ejemplo `"v6.1.1"` o usando `esp_get_idf_version()` de `esp_idf_version.h`) coincide con la última versión de GitHub.
