"""
Empaqueta la carpeta 'proyecto/' en un ZIP limpio y portable para llevar a otra PC,
excluyendo .venv, __pycache__, build/ y archivos temporales propios de cada máquina.
"""

from __future__ import annotations

import os
import pathlib
import zipfile

EXCLUDED_DIRS = {".venv", "__pycache__", "build", ".git"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def main() -> int:
    script_dir = pathlib.Path(__file__).resolve().parent
    project_root = script_dir.parent
    out_zip = project_root.parent / "proyecto_portable.zip"

    count = 0
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(project_root):
            # Filtrar carpetas que no deben copiarse entre PCs
            dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
            for fn in filenames:
                if pathlib.Path(fn).suffix.lower() in EXCLUDED_SUFFIXES:
                    continue
                if fn == out_zip.name:
                    continue
                full_path = pathlib.Path(dirpath) / fn
                arcname = pathlib.Path("proyecto") / full_path.relative_to(project_root)
                zf.write(full_path, arcname.as_posix())
                count += 1

    size_mb = out_zip.stat().st_size / (1024 * 1024)
    print(f"[OK] Paquete portable creado: {out_zip}")
    print(f"     Archivos incluidos: {count} | Tamaño: {size_mb:.2f} MB")
    print("     (Excluidos automáticamente: .venv, __pycache__, build)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
