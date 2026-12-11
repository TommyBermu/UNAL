"""Helper interactivo seguro para actualizar main/secrets.h antes de compilar."""

from __future__ import annotations

import pathlib
import re
import socket
import sys


def detect_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> int:
    if len(sys.argv) < 2:
        print("Uso: python actualizar_secrets.py <ruta_a_secrets.h>")
        return 1

    secrets_path = pathlib.Path(sys.argv[1])
    if not secrets_path.is_file():
        print(f"[ERROR] No existe {secrets_path}")
        return 1

    content = secrets_path.read_text(encoding="utf-8")
    lan_ip = detect_lan_ip()

    print(f"\nIP local detectada de esta PC: {lan_ip}")
    new_ssid = input("Nuevo WIFI_SSID (Enter para mantener el actual): ").strip()
    new_pass = input("Nuevo WIFI_PASSWORD (Enter para mantener el actual): ").strip()
    new_ip = input(f"IP del servidor Flask (Enter para usar {lan_ip}): ").strip() or lan_ip
    new_dev = input("Nuevo DEVICE_ID (Enter para mantener el actual): ").strip()

    updates = [
        ("WIFI_SSID", new_ssid),
        ("WIFI_PASSWORD", new_pass),
        ("MANAGEMENT_URL", f"http://{new_ip}:8080/iot/report" if new_ip else ""),
        ("DEVICE_ID", new_dev),
    ]

    for key, val in updates:
        if val:
            safe_val = val.replace("\\", "\\\\").replace('"', '\\"')
            content = re.sub(
                rf'(#define\s+{key}\s+)"[^"]*"',
                lambda m, v=safe_val: f'{m.group(1)}"{v}"',
                content,
            )

    secrets_path.write_text(content, encoding="utf-8")
    print(f"[OK] {secrets_path} actualizado correctamente.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
