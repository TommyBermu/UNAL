"""
ESP-IDF IoT Version, Hash & Vulnerability Monitor (Flask Server).

Compatible with the existing ESP32 agent (`POST /iot/report` on port 8080)
accepting JSON payloads: {"device_id", "firmware_version", "sha256"}.
"""

from __future__ import annotations

import json
import os
import queue
import socket
import threading
from datetime import datetime
from typing import Any, Dict, List

from flask import Flask, Response, jsonify, render_template, request, stream_with_context
from flask_cors import CORS

from services.github_service import (
    GitHubReleaseService,
    format_version_tuple,
    normalize_hash,
    parse_version_tuple,
)
from services.storage import Storage
from services.vuln_service import VulnerabilityService

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "iot_monitor.db")

app = Flask(__name__, template_folder="templates", static_folder="static")
CORS(app)

storage = Storage(DB_PATH)
github_service = GitHubReleaseService(storage)
vuln_service = VulnerabilityService(storage)

# Simple thread-safe SSE subscriber registry for real-time browser updates
_sse_lock = threading.Lock()
_sse_subscribers: List["queue.Queue[str]"] = []


def _broadcast_event(event_type: str, payload: Dict[str, Any]) -> None:
    message = f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
    with _sse_lock:
        dead: List["queue.Queue[str]"] = []
        for sub in _sse_subscribers:
            try:
                sub.put_nowait(message)
            except queue.Full:
                dead.append(sub)
        for sub in dead:
            _sse_subscribers.remove(sub)


def _get_comparison_mode() -> str:
    mode = storage.get_setting("comparison_mode", "strict_hash")
    return mode if mode in ("strict_hash", "hybrid_version") else "strict_hash"


def _get_local_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


def evaluate_report(
    device_id: str, firmware_version: str, raw_sha256: str
) -> Dict[str, Any]:
    """Compare incoming ESP32 report against latest GitHub ESP-IDF release & lookup CVEs."""
    now = datetime.now()
    received_at_iso = now.isoformat(timespec="seconds")
    received_at_display = now.strftime("%d/%m/%Y %H:%M:%S")

    device_hash = normalize_hash(raw_sha256)
    comparison_mode = _get_comparison_mode()

    latest = github_service.get_latest_release()
    latest_tag = latest.get("tag_name") or ""
    latest_sha256 = latest.get("release_sha256") or ""
    latest_commit_sha = latest.get("commit_sha") or ""

    # 1. Compare hash against GitHub official latest hashes (and known older releases)
    known_release = github_service.resolve_hash_to_known_release(device_hash, latest)
    hash_match = bool(known_release and known_release.get("is_latest"))
    hash_match_type = (
        known_release.get("match_type") if known_release else "mismatch"
    )

    # 2. Parse & compare ESP-IDF version
    device_ver_tuple = parse_version_tuple(firmware_version)
    if device_ver_tuple is None and known_release and known_release.get("tag_name"):
        device_ver_tuple = parse_version_tuple(known_release["tag_name"])
    latest_ver_tuple = parse_version_tuple(latest_tag)

    parsed_version = format_version_tuple(device_ver_tuple)
    version_match = bool(
        device_ver_tuple is not None
        and latest_ver_tuple is not None
        and device_ver_tuple >= latest_ver_tuple
    )

    # 3. Determine comparison verdict
    if comparison_mode == "strict_hash":
        if hash_match:
            status = "ACTUALIZADO"
            match_labels = {
                "release_sha256": "SHA-256 oficial del release en GitHub",
                "commit_sha": "Commit Hash Git oficial de ESP-IDF en GitHub",
                "commit_sha256": "SHA-256 del Commit Hash oficial de ESP-IDF en GitHub",
                "tag_sha": "Tag SHA de Git en GitHub",
                "version_string_sha256": "SHA-256 de la etiqueta de versión en GitHub",
            }
            label = match_labels.get(hash_match_type, "hash oficial de GitHub")
            status_reason = (
                f"El hash recibido coincide exactamente con el {label} "
                f"de la última versión ({latest_tag})."
            )
        else:
            status = "DESACTUALIZADO"
            if known_release and not known_release.get("is_latest"):
                status_reason = (
                    f"El hash corresponde a una versión anterior en GitHub "
                    f"({known_release['tag_name']}) y difiere de la última ({latest_tag})."
                )
            elif (
                device_ver_tuple
                and latest_ver_tuple
                and device_ver_tuple < latest_ver_tuple
            ):
                status_reason = (
                    f"El hash SHA-256 no coincide con GitHub ({latest_tag}) y la versión "
                    f"reportada ({parsed_version}) es anterior a {latest_tag}."
                )
            elif version_match:
                status_reason = (
                    f"La versión reportada ({parsed_version}) coincide con {latest_tag}, "
                    f"pero el hash SHA-256 del ESP32 no coincide con el hash oficial de GitHub "
                    f"(modo estricto por hash)."
                )
            else:
                status_reason = (
                    f"El hash SHA-256 enviado por el ESP32 no coincide con el hash oficial "
                    f"de la última versión de ESP-IDF en GitHub ({latest_tag})."
                )
    else:  # hybrid_version
        if hash_match:
            status = "ACTUALIZADO"
            status_reason = (
                f"El hash recibido coincide exactamente con la última versión oficial "
                f"de ESP-IDF en GitHub ({latest_tag})."
            )
        elif version_match:
            status = "ACTUALIZADO"
            status_reason = (
                f"La versión de ESP-IDF reportada ({parsed_version}) está al día con "
                f"GitHub ({latest_tag}). El SHA-256 corresponde a la partición compilada del ESP32."
            )
        else:
            status = "DESACTUALIZADO"
            status_reason = (
                f"La versión reportada ({parsed_version or firmware_version}) está desactualizada "
                f"respecto a {latest_tag} en GitHub y el hash no coincide."
            )

    # 4. If outdated, find all known vulnerabilities for the device's ESP-IDF version;
    #    if none are detected, fetch the changelog between the device version and latest.
    vulnerabilities: List[Dict[str, Any]] = []
    severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    vuln_lookup_note = None
    changelog: Dict[str, Any] | None = None

    if status == "DESACTUALIZADO":
        target_ver = parsed_version or firmware_version
        vuln_result = vuln_service.find_vulnerabilities_for_version(target_ver)
        vulnerabilities = vuln_result.get("vulnerabilities", [])
        severity_counts = vuln_result.get("severity_counts", severity_counts)
        vuln_lookup_note = vuln_result.get("note")

        if not vulnerabilities:
            try:
                changelog = github_service.get_changes_between_versions(
                    target_ver, latest_tag
                )
            except Exception as exc:  # noqa: BLE001
                changelog = {
                    "from_version": target_ver,
                    "to_version": latest_tag,
                    "compare_url": latest.get("html_url"),
                    "total_commits": None,
                    "releases_count": 0,
                    "total_change_items": 0,
                    "releases": [],
                    "commits": [],
                    "warning": f"No se pudieron obtener cambios desde GitHub: {exc}",
                }

    report_payload: Dict[str, Any] = {
        "received_at": received_at_iso,
        "received_at_display": received_at_display,
        "device_id": device_id,
        "firmware_version": firmware_version,
        "parsed_version": parsed_version,
        "device_sha256": device_hash,
        "latest_version": latest_tag,
        "latest_sha256": latest_sha256,
        "latest_commit_sha": latest_commit_sha,
        "hash_match": hash_match,
        "hash_match_type": hash_match_type,
        "version_match": version_match,
        "status": status,
        "status_reason": status_reason,
        "comparison_mode": comparison_mode,
        "vuln_count": len(vulnerabilities),
        "critical_count": severity_counts.get("CRITICAL", 0),
        "high_count": severity_counts.get("HIGH", 0),
        "medium_count": severity_counts.get("MEDIUM", 0),
        "low_count": severity_counts.get("LOW", 0),
        "severity_counts": severity_counts,
        "vulnerabilities": vulnerabilities,
        "vuln_lookup_note": vuln_lookup_note,
        "changelog": changelog,
        "has_changelog": bool(
            changelog and (changelog.get("releases") or changelog.get("commits"))
        ),
    }
    return report_payload


# ----------------------------------------------------------------------
# ESP32 Ingestion Endpoint (100% compatible with existing ESP32 firmware)
# ----------------------------------------------------------------------
@app.route("/iot/report", methods=["POST"])
def receive_report():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "JSON invalido"}), 400

    device_id = str(data.get("device_id") or "").strip()
    firmware_version = str(data.get("firmware_version") or "").strip()
    sha256 = str(data.get("sha256") or "").strip()

    if not all([device_id, firmware_version, sha256]):
        return jsonify({"error": "Faltan campos"}), 400

    evaluated = evaluate_report(device_id, firmware_version, sha256)
    saved = storage.save_report(evaluated)

    print("\n" + "=" * 60)
    print("                 NUEVO REPORTE IoT")
    print("=" * 60)
    print(f"Dispositivo:      {saved['device_id']}")
    print(f"Firmware:         {saved['firmware_version']} (parseado: {saved['parsed_version'] or 'N/A'})")
    print(f"Hash ESP32:       {saved['device_sha256']}")
    print(f"Última GitHub:    {saved['latest_version']} | Commit: {saved['latest_commit_sha']}")
    print(f"                  SHA-256 release: {saved['latest_sha256']}")
    print(f"Estado:           {saved['status']} (Hash coincide: {'SI' if saved['hash_match'] else 'NO'})")
    print(f"Vulnerabilidades: {saved['vuln_count']}")
    if saved["status"] == "DESACTUALIZADO" and saved["vuln_count"] == 0 and saved.get("changelog"):
        cl = saved["changelog"]
        print(
            f"Cambios a {cl.get('to_version')}:  "
            f"{cl.get('total_change_items', 0)} novedades en {cl.get('releases_count', 0)} release(s)"
            + (f" ({cl['total_commits']} commits)" if cl.get("total_commits") else "")
        )
    print(f"Fecha y hora:     {saved['received_at_display']}")
    print("=" * 60 + "\n", flush=True)

    # Notify connected web dashboard tabs immediately via SSE
    _broadcast_event("new_report", {"report": saved})

    cl_obj = saved.get("changelog") or {}
    return jsonify(
        {
            "status": "received",
            "report_id": saved["id"],
            "device_id": saved["device_id"],
            "comparison_status": saved["status"],
            "hash_match": saved["hash_match"],
            "version_match": saved["version_match"],
            "latest_version": saved["latest_version"],
            "latest_sha256": saved["latest_sha256"],
            "received_at": saved["received_at_display"],
            "vulnerabilities_count": saved["vuln_count"],
            "changelog_releases_count": cl_obj.get("releases_count", 0),
            "changelog_items_count": cl_obj.get("total_change_items", 0),
        }
    ), 200


# ----------------------------------------------------------------------
# Web Dashboard & JSON APIs
# ----------------------------------------------------------------------
@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def api_state():
    latest_github = github_service.get_latest_release()
    catalog = vuln_service.get_catalog()
    devices = storage.get_latest_per_device()
    history = storage.get_recent_reports(limit=100, include_vulns=False)
    total_reports = storage.get_total_reports_count()
    comparison_mode = _get_comparison_mode()

    up_to_date = sum(1 for d in devices if d["status"] == "ACTUALIZADO")
    outdated = sum(1 for d in devices if d["status"] == "DESACTUALIZADO")
    total_device_vulns = sum(d["vuln_count"] for d in devices if d["status"] == "DESACTUALIZADO")

    lan_ip = _get_local_lan_ip()
    port = int(os.environ.get("PORT", "8080"))

    return jsonify(
        {
            "github_latest": {
                k: v for k, v in latest_github.items() if k != "recent_releases"
            },
            "recent_releases_count": len(latest_github.get("recent_releases", [])),
            "vuln_catalog": {
                "total": catalog.get("total", 0),
                "ghsa_count": catalog.get("ghsa_count", 0),
                "nvd_count": catalog.get("nvd_count", 0),
                "synced_at": catalog.get("synced_at"),
                "synced_at_display": catalog.get("synced_at_display"),
                "stale": catalog.get("stale", False),
                "warning": catalog.get("warning"),
            },
            "comparison_mode": comparison_mode,
            "stats": {
                "devices_total": len(devices),
                "devices_up_to_date": up_to_date,
                "devices_outdated": outdated,
                "total_reports": total_reports,
                "active_vulnerabilities": total_device_vulns,
            },
            "devices": devices,
            "history": history,
            "endpoint_info": {
                "local_url": f"http://127.0.0.1:{port}/iot/report",
                "lan_url": f"http://{lan_ip}:{port}/iot/report",
            },
        }
    )


@app.route("/api/reports/<int:report_id>", methods=["GET"])
def api_report_detail(report_id: int):
    report = storage.get_report_by_id(report_id)
    if not report:
        return jsonify({"error": "Reporte no encontrado"}), 404
    return jsonify(report)


@app.route("/api/reports", methods=["DELETE"])
def api_clear_reports():
    deleted = storage.clear_reports()
    _broadcast_event("history_cleared", {"deleted": deleted})
    return jsonify({"deleted": deleted})


@app.route("/api/sync", methods=["POST"])
def api_sync():
    latest_github = github_service.get_latest_release(force_refresh=True)
    catalog = vuln_service.get_catalog(force_refresh=True)
    payload = {
        "github_latest": {
            k: v for k, v in latest_github.items() if k != "recent_releases"
        },
        "vuln_catalog": {
            "total": catalog.get("total", 0),
            "ghsa_count": catalog.get("ghsa_count", 0),
            "nvd_count": catalog.get("nvd_count", 0),
            "synced_at_display": catalog.get("synced_at_display"),
            "stale": catalog.get("stale", False),
            "warning": catalog.get("warning"),
        },
    }
    _broadcast_event("sync_updated", payload)
    return jsonify(payload)


@app.route("/api/settings/mode", methods=["POST"])
def api_set_mode():
    data = request.get_json(silent=True) or {}
    mode = str(data.get("mode") or "").strip()
    if mode not in ("strict_hash", "hybrid_version"):
        return jsonify({"error": "Modo inválido. Usa 'strict_hash' o 'hybrid_version'."}), 400
    storage.set_setting("comparison_mode", mode, datetime.now().isoformat(timespec="seconds"))
    _broadcast_event("mode_changed", {"comparison_mode": mode})
    return jsonify({"comparison_mode": mode})


@app.route("/api/vulnerabilities", methods=["GET"])
def api_lookup_vulnerabilities():
    version = (request.args.get("version") or "").strip()
    if not version:
        return jsonify({"error": "Parámetro 'version' requerido (ej. ?version=v5.3.1)"}), 400
    result = vuln_service.find_vulnerabilities_for_version(version)
    return jsonify(result)


@app.route("/api/changelog", methods=["GET"])
def api_lookup_changelog():
    from_ver = (request.args.get("from") or "").strip()
    to_ver = (request.args.get("to") or "").strip() or None
    if not from_ver:
        return jsonify({"error": "Parámetro 'from' requerido (ej. ?from=v5.5.6)"}), 400
    result = github_service.get_changes_between_versions(from_ver, to_ver)
    return jsonify(result)


@app.route("/api/stream", methods=["GET"])
def api_stream():
    """Server-Sent Events stream for instant updates when ESP32 reports arrive."""
    client_queue: "queue.Queue[str]" = queue.Queue(maxsize=50)
    with _sse_lock:
        _sse_subscribers.append(client_queue)

    def event_generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    msg = client_queue.get(timeout=20)
                    yield msg
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            with _sse_lock:
                if client_queue in _sse_subscribers:
                    _sse_subscribers.remove(client_queue)

    return Response(
        stream_with_context(event_generator()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _warmup_caches() -> None:
    """Pre-warm GitHub & NVD caches in background on startup."""
    try:
        github_service.get_latest_release()
        vuln_service.get_catalog()
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Pre-carga inicial de caché incompleta: {exc}", flush=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    threading.Thread(target=_warmup_caches, daemon=True).start()
    print(f"\n>>> Servidor IoT ESP-IDF Monitor iniciado en http://0.0.0.0:{port}")
    print(f">>> Panel web:          http://127.0.0.1:{port}/")
    print(f">>> Endpoint ESP32 LAN: http://{_get_local_lan_ip()}:{port}/iot/report\n", flush=True)
    app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        threaded=True,
    )
