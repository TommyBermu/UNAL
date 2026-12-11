#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "============================================================"
echo "  Compilar y Flashear Agente ESP32 (ESP-IDF 5.5.6 / 6.1.1)"
echo "============================================================"
echo

# 1. Elegir versión (argumento CLI o menú interactivo)
VER="${1:-}"
if [[ -z "${VER}" ]]; then
  echo "Selecciona la versión de ESP-IDF a compilar:"
  echo "  [1] ESP-IDF v5.5.6  (iot-integrity-agent-5.5.6)"
  echo "  [2] ESP-IDF v6.1.1  (iot-integrity-agent-6.1.1)"
  echo
  read -r -p "Elige 1 o 2: " CHOICE
  case "${CHOICE}" in
    1) VER="5.5.6" ;;
    2) VER="6.1.1" ;;
    *) echo "[ERROR] Opción inválida."; exit 1 ;;
  esac
fi

if [[ "${VER}" != "5.5.6" && "${VER}" != "6.1.1" ]]; then
  echo "[ERROR] Versión no soportada: ${VER}. Usa 5.5.6 o 6.1.1."
  exit 1
fi

AGENT_DIR="${PROJECT_ROOT}/iot-integrity-agent-${VER}"
if [[ ! -f "${AGENT_DIR}/main/main.c" ]]; then
  echo "[ERROR] No se encontró el proyecto en ${AGENT_DIR}"
  exit 1
fi

echo "[OK] Proyecto seleccionado: ${AGENT_DIR}"

# 2. Buscar automáticamente la instalación de ESP-IDF correspondiente
FOUND_IDF=""
if [[ -n "${IDF_PATH:-}" && "${IDF_PATH}" == *"${VER}"* && -f "${IDF_PATH}/export.sh" ]]; then
  FOUND_IDF="${IDF_PATH}"
fi

CANDIDATES=(
  "${HOME}/esp/v${VER}/esp-idf"
  "${HOME}/esp/esp-idf-v${VER}"
  "${HOME}/.espressif/frameworks/esp-idf-v${VER}"
  "${HOME}/.espressif/v${VER}/esp-idf"
  "/opt/esp/v${VER}/esp-idf"
  "/opt/esp-idf-v${VER}"
)

if [[ -z "${FOUND_IDF}" ]]; then
  for dir in "${CANDIDATES[@]}"; do
    if [[ -f "${dir}/export.sh" ]]; then
      FOUND_IDF="${dir}"
      break
    fi
  done
fi

if [[ -z "${FOUND_IDF}" ]]; then
  echo
  echo "[INFO] No se detectó automáticamente ESP-IDF v${VER} en rutas comunes."
  echo "       Ejemplo: ${HOME}/esp/v${VER}/esp-idf"
  read -r -p "Ingresa la ruta a ESP-IDF v${VER} (donde está export.sh): " FOUND_IDF
  FOUND_IDF="${FOUND_IDF/#\~/$HOME}"
fi

if [[ ! -f "${FOUND_IDF}/export.sh" ]]; then
  echo "[ERROR] No se encontró ${FOUND_IDF}/export.sh"
  echo "        Instala ESP-IDF v${VER} primero en esta PC."
  exit 1
fi

echo "[OK] ESP-IDF v${VER} encontrado en: ${FOUND_IDF}"

# 3. Opción rápida para actualizar Wi-Fi o IP del servidor en main/secrets.h
SECRETS_FILE="${AGENT_DIR}/main/secrets.h"
if [[ -f "${SECRETS_FILE}" ]]; then
  echo
  echo "Configuración actual en main/secrets.h:"
  cat "${SECRETS_FILE}"
  echo
  read -r -p "¿Deseas actualizar Wi-Fi o la IP del servidor antes de compilar? [s/N]: " EDIT_SECRETS
  if [[ "${EDIT_SECRETS}" =~ ^[sS]$ ]]; then
    python3 "${SCRIPT_DIR}/actualizar_secrets.py" "${SECRETS_FILE}"
  fi
fi

# 4. Cargar entorno ESP-IDF y compilar desde cero
echo
echo "[1/3] Cargando entorno ESP-IDF v${VER}..."
export IDF_PATH="${FOUND_IDF}"
# shellcheck source=/dev/null
source "${FOUND_IDF}/export.sh"

cd "${AGENT_DIR}"

echo
echo "[2/3] Limpiando compilación previa (idf.py fullclean)..."
idf.py fullclean

echo
echo "[3/3] Compilando firmware para ESP-IDF v${VER} (idf.py build)..."
idf.py build

echo
echo "============================================================"
echo "  [OK] Compilación completada correctamente (ESP-IDF v${VER})"
echo "============================================================"
echo

read -r -p "¿Deseas flashear al ESP32 y abrir monitor ahora? [S/n]: " DO_FLASH
if [[ "${DO_FLASH}" =~ ^[nN]$ ]]; then
  echo "Listo. Puedes flashear luego con: idf.py flash monitor"
  exit 0
fi

read -r -p "Puerto serial del ESP32 (ej. /dev/ttyUSB0, o Enter para autodetección): " SERIAL_PORT
if [[ -z "${SERIAL_PORT}" ]]; then
  idf.py flash monitor
else
  idf.py -p "${SERIAL_PORT}" flash monitor
fi
