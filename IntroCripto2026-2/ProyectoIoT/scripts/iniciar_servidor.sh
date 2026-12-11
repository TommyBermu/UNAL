#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SERVER_DIR="${PROJECT_ROOT}/iot-management"

echo "============================================================"
echo "  Monitor IoT ESP-IDF - Inicio Automático del Servidor"
echo "============================================================"
echo

if [[ ! -f "${SERVER_DIR}/app.py" ]]; then
  echo "[ERROR] No se encontró ${SERVER_DIR}/app.py"
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 no está instalado. Instálalo con tu gestor de paquetes (ej. sudo apt install python3 python3-venv)."
  exit 1
fi

echo "[OK] $(python3 --version)"
cd "${SERVER_DIR}"

# Verificar si .venv existe y es funcional en esta PC (si vino de otra PC o SO, se recrea)
RECREATE_VENV=0
if [[ ! -x "${SERVER_DIR}/.venv/bin/python" ]]; then
  RECREATE_VENV=1
elif ! "${SERVER_DIR}/.venv/bin/python" --version >/dev/null 2>&1; then
  RECREATE_VENV=1
fi

if [[ "${RECREATE_VENV}" -eq 1 ]]; then
  if [[ -d "${SERVER_DIR}/.venv" ]]; then
    echo "[INFO] Eliminando .venv anterior incompatible con esta PC..."
    rm -rf "${SERVER_DIR}/.venv"
  fi
  echo "[1/3] Creando entorno virtual .venv..."
  python3 -m venv "${SERVER_DIR}/.venv"
fi

VENV_PY="${SERVER_DIR}/.venv/bin/python"

echo "[2/3] Verificando e instalando dependencias..."
"${VENV_PY}" -m pip install --upgrade pip --quiet
"${VENV_PY}" -m pip install -r "${SERVER_DIR}/requirements.txt" --quiet

echo
echo "[3/3] Iniciando servidor Flask en el puerto 8080..."
echo "      Panel web: http://127.0.0.1:8080/"
echo "      Si usas firewall (UFW), abre el puerto con: sudo ufw allow 8080/tcp"
echo

exec "${VENV_PY}" "${SERVER_DIR}/app.py"
