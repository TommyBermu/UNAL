"""ESP-IDF vulnerability lookup service combining GitHub Security Advisories & NIST NVD."""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

from services.github_service import GITHUB_API_BASE, parse_version_tuple
from services.storage import Storage

VULN_CACHE_KEY = "espidf_vuln_catalog_cache"
DEFAULT_VULN_TTL_SECONDS = 3600  # 1 hour

SEVERITY_RANK = {
    "CRITICAL": 4,
    "HIGH": 3,
    "MEDIUM": 2,
    "MODERATE": 2,
    "LOW": 1,
    "UNKNOWN": 0,
}

OPERATOR_CLAUSE_RE = re.compile(r"^\s*(<=|>=|<|>|==|=)\s*(v?\d+(?:\.\d+){1,2})\s*$")


def _clean_markdown_text(text: str, max_len: int = 420) -> str:
    """Convert raw GitHub Advisory Markdown into clean, readable plain prose."""
    if not text:
        return ""
    cleaned = text
    # Convert markdown links [label](url) -> label
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Remove markdown headings like '## Description' or '### Software component'
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s+[^\n]*$", "", cleaned)
    # Remove bold/italic/code markers without eating underscores inside C identifiers
    cleaned = re.sub(r"[*`~]+", "", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    # Remove leading bullet dashes/asterisks
    cleaned = re.sub(r"(?m)^\s*[-•]\s+", "", cleaned)
    # Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def _normalize_severity(raw: Optional[str], score: Optional[float] = None) -> str:
    if raw:
        upper = str(raw).strip().upper()
        if upper == "MODERATE":
            return "MEDIUM"
        if upper in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
            return upper
    if score is not None:
        if score >= 9.0:
            return "CRITICAL"
        if score >= 7.0:
            return "HIGH"
        if score >= 4.0:
            return "MEDIUM"
        if score > 0:
            return "LOW"
    return "UNKNOWN"


def _evaluate_operator_range(
    device_ver: Tuple[int, int, int], range_str: str
) -> Optional[bool]:
    """Evaluate explicit semver operator expressions like '>= 5.0, < 5.0.7'."""
    clauses = [c.strip() for c in range_str.split(",") if c.strip()]
    if not clauses:
        return None
    parsed_clauses: List[Tuple[str, Tuple[int, int, int]]] = []
    for clause in clauses:
        m = OPERATOR_CLAUSE_RE.match(clause)
        if not m:
            return None
        v = parse_version_tuple(m.group(2))
        if v is None:
            return None
        parsed_clauses.append((m.group(1), v))

    for op, target in parsed_clauses:
        if op == "<=" and not (device_ver <= target):
            return False
        if op == "<" and not (device_ver < target):
            return False
        if op == ">=" and not (device_ver >= target):
            return False
        if op == ">" and not (device_ver > target):
            return False
        if op in ("=", "==") and not (device_ver == target):
            return False
    return True


def _matches_ghsa_range(
    device_ver: Tuple[int, int, int], entry: Dict[str, Any]
) -> Tuple[bool, Optional[str]]:
    """
    Match a device version against a GitHub Security Advisory vulnerability entry.

    Espressif publishes GHSA entries per release branch with the highest affected
    patch in `vulnerable_version_range` (e.g. 'v5.3.5') and first fix in
    `patched_versions` (e.g. 'v5.3.6'). We also support explicit comparator syntax.
    """
    raw_range = (entry.get("raw_range") or "").strip()
    raw_patched = (entry.get("raw_patched") or "").strip()

    if not raw_range or raw_range.upper() in ("NA", "N/A", "NONE"):
        return False, None

    # 1. Explicit comparator operators (e.g., "<= 5.3.5" or ">= 5.1, < 5.1.4")
    op_result = _evaluate_operator_range(device_ver, raw_range)
    if op_result is not None:
        return op_result, (raw_patched or None)

    # 2. Espressif branch notation (e.g., "v5.3.5" -> same branch 5.3, <= 5.3.5)
    max_vuln = parse_version_tuple(raw_range)
    if max_vuln is None:
        return False, None
    patched_ver = parse_version_tuple(raw_patched)

    same_branch = (device_ver[0], device_ver[1]) == (max_vuln[0], max_vuln[1])
    if not same_branch:
        return False, None

    if device_ver <= max_vuln:
        if patched_ver and (patched_ver[0], patched_ver[1]) == (
            device_ver[0],
            device_ver[1],
        ):
            if device_ver >= patched_ver:
                return False, None
        return True, (raw_patched or None)

    return False, None


def _matches_cpe_range(
    device_ver: Tuple[int, int, int], cpe: Dict[str, Any]
) -> Tuple[bool, Optional[str]]:
    """Match a device version against a normalized NVD espressif:esp-idf CPE rule."""
    exact_v = parse_version_tuple(cpe.get("exact_version"))
    v_start_inc = parse_version_tuple(cpe.get("versionStartIncluding"))
    v_start_exc = parse_version_tuple(cpe.get("versionStartExcluding"))
    v_end_inc = parse_version_tuple(cpe.get("versionEndIncluding"))
    v_end_exc = parse_version_tuple(cpe.get("versionEndExcluding"))

    has_bounds = any([v_start_inc, v_start_exc, v_end_inc, v_end_exc])

    if has_bounds:
        # Guard against non-ESP-IDF app version numbers like 1.0.0 matching unbounded upper rules
        if not v_start_inc and not v_start_exc and device_ver < (2, 0, 0):
            return False, None
        if v_start_inc and device_ver < v_start_inc:
            return False, None
        if v_start_exc and device_ver <= v_start_exc:
            return False, None
        if v_end_inc and device_ver > v_end_inc:
            return False, None
        if v_end_exc and device_ver >= v_end_exc:
            return False, None

        patched_hint = None
        if cpe.get("versionEndExcluding"):
            patched_hint = f"v{cpe['versionEndExcluding']}"
        elif cpe.get("versionEndIncluding"):
            patched_hint = f"> v{cpe['versionEndIncluding']}"
        return True, patched_hint

    if exact_v is not None:
        if device_ver == exact_v:
            return True, None
        # NVD often mirrors GHSA's branch-max affected patch as an exact CPE (e.g. 5.2.6)
        if (device_ver[0], device_ver[1]) == (exact_v[0], exact_v[1]) and device_ver <= exact_v:
            return True, None

    return False, None


class VulnerabilityService:
    """Fetches, merges, caches, and queries ESP-IDF vulnerabilities from GHSA and NIST NVD."""

    def __init__(
        self, storage: Storage, ttl_seconds: int = DEFAULT_VULN_TTL_SECONDS
    ) -> None:
        self.storage = storage
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._catalog: Optional[Dict[str, Any]] = None
        self._last_fetched_ts: float = 0.0

    def _github_headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ESP-IDF-IoT-Monitor/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def get_catalog(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Return merged vulnerability catalog (cached in memory + SQLite)."""
        with self._lock:
            now = time.time()
            if (
                not force_refresh
                and self._catalog is not None
                and (now - self._last_fetched_ts) < self.ttl_seconds
            ):
                return self._catalog

            try:
                catalog = self._fetch_merged_catalog()
                self._catalog = catalog
                self._last_fetched_ts = now
                self.storage.set_json_cache(
                    VULN_CACHE_KEY, catalog, catalog["synced_at"]
                )
                return catalog
            except Exception as exc:  # noqa: BLE001
                cached = self._catalog or self.storage.get_json_cache(VULN_CACHE_KEY)
                if cached:
                    fallback = dict(cached)
                    fallback["stale"] = True
                    fallback["warning"] = f"Usando caché local de CVEs ({exc})"
                    self._catalog = fallback
                    return fallback
                now_local = datetime.now()
                return {
                    "items": [],
                    "total": 0,
                    "ghsa_count": 0,
                    "nvd_count": 0,
                    "synced_at": now_local.isoformat(timespec="seconds"),
                    "synced_at_display": now_local.strftime("%d/%m/%Y %H:%M:%S"),
                    "stale": True,
                    "warning": f"No se pudieron obtener vulnerabilidades: {exc}",
                }

    def _fetch_merged_catalog(self) -> Dict[str, Any]:
        merged: Dict[str, Dict[str, Any]] = {}
        ghsa_count = 0
        nvd_count = 0
        warnings: List[str] = []

        # 1. Fetch GitHub Security Advisories for espressif/esp-idf
        try:
            ghsa_resp = requests.get(
                f"{GITHUB_API_BASE}/security-advisories",
                params={"per_page": 100},
                headers=self._github_headers(),
                timeout=20,
            )
            ghsa_resp.raise_for_status()
            advisories = ghsa_resp.json()
            if isinstance(advisories, list):
                ghsa_count = len(advisories)
                for adv in advisories:
                    cve_id = (adv.get("cve_id") or "").strip().upper() or None
                    ghsa_id = (adv.get("ghsa_id") or "").strip() or None
                    key = cve_id or ghsa_id
                    if not key:
                        continue

                    cvss_obj = adv.get("cvss") or {}
                    raw_score = cvss_obj.get("score")
                    score = (
                        float(raw_score)
                        if isinstance(raw_score, (int, float)) and raw_score > 0
                        else None
                    )
                    severity = _normalize_severity(adv.get("severity"), score)

                    branch_ranges: List[Dict[str, Any]] = []
                    components: List[str] = []
                    for v_entry in adv.get("vulnerabilities", []) or []:
                        pkg_name = (
                            (v_entry.get("package") or {}).get("name") or "ESP-IDF"
                        ).strip()
                        if pkg_name and pkg_name not in components:
                            components.append(pkg_name)
                        branch_ranges.append(
                            {
                                "component": pkg_name,
                                "raw_range": (
                                    v_entry.get("vulnerable_version_range") or ""
                                ).strip(),
                                "raw_patched": (
                                    v_entry.get("patched_versions") or ""
                                ).strip(),
                            }
                        )

                    summary = (adv.get("summary") or "").strip()
                    description = (adv.get("description") or summary).strip()
                    clean_desc = _clean_markdown_text(description, max_len=420) or summary

                    merged[key] = {
                        "id": key,
                        "cve_id": cve_id,
                        "ghsa_id": ghsa_id,
                        "title": summary or key,
                        "description": clean_desc,
                        "severity": severity,
                        "cvss_score": score,
                        "cvss_vector": cvss_obj.get("vector_string") or None,
                        "component": ", ".join(components) if components else "ESP-IDF",
                        "published_at": adv.get("published_at") or "",
                        "github_url": adv.get("html_url") or None,
                        "nvd_url": (
                            f"https://nvd.nist.gov/vuln/detail/{cve_id}"
                            if cve_id
                            else None
                        ),
                        "sources": ["GitHub Advisory"],
                        "branch_ranges": branch_ranges,
                        "cpe_ranges": [],
                    }
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"GitHub Advisories: {exc}")

        # 2. Fetch NIST NVD API v2.0 CVEs for ESP-IDF
        try:
            nvd_headers = {"User-Agent": "ESP-IDF-IoT-Monitor/1.0"}
            nvd_key = os.environ.get("NVD_API_KEY", "").strip()
            if nvd_key:
                nvd_headers["apiKey"] = nvd_key

            nvd_resp = requests.get(
                "https://services.nvd.nist.gov/rest/json/cves/2.0",
                params={"keywordSearch": "ESP-IDF", "resultsPerPage": 100},
                headers=nvd_headers,
                timeout=25,
            )
            nvd_resp.raise_for_status()
            nvd_data = nvd_resp.json()
            vulns = nvd_data.get("vulnerabilities", []) or []
            nvd_count = len(vulns)

            for wrapper in vulns:
                cve = wrapper.get("cve") or {}
                cve_id = (cve.get("id") or "").strip().upper()
                if not cve_id:
                    continue

                # Extract English description
                desc_text = ""
                for d in cve.get("descriptions", []) or []:
                    if d.get("lang") == "en":
                        desc_text = (d.get("value") or "").strip()
                        break
                if not desc_text and cve.get("descriptions"):
                    desc_text = (cve["descriptions"][0].get("value") or "").strip()

                # Extract CVSS metric (prefer v3.1 > v3.0 > v4.0 > v2)
                metrics = cve.get("metrics") or {}
                score = None
                raw_sev = None
                vector = None
                for metric_key in (
                    "cvssMetricV31",
                    "cvssMetricV30",
                    "cvssMetricV40",
                    "cvssMetricV2",
                ):
                    entries = metrics.get(metric_key) or []
                    if entries:
                        first = entries[0]
                        cvss_data = first.get("cvssData") or {}
                        score = cvss_data.get("baseScore")
                        raw_sev = cvss_data.get("baseSeverity") or first.get(
                            "baseSeverity"
                        )
                        vector = cvss_data.get("vectorString")
                        break

                severity = _normalize_severity(raw_sev, score)

                # Extract espressif:esp-idf CPE rules
                cpe_ranges: List[Dict[str, Any]] = []
                for cfg in cve.get("configurations", []) or []:
                    for node in cfg.get("nodes", []) or []:
                        for m in node.get("cpeMatch", []) or []:
                            if not m.get("vulnerable", False):
                                continue
                            criteria = m.get("criteria") or ""
                            if ":espressif:esp-idf:" not in criteria.lower():
                                continue
                            parts = criteria.split(":")
                            ver_part = parts[5] if len(parts) > 5 else "*"
                            exact_version = (
                                ver_part
                                if ver_part not in ("*", "-", "")
                                else None
                            )
                            cpe_ranges.append(
                                {
                                    "criteria": criteria,
                                    "exact_version": exact_version,
                                    "versionStartIncluding": m.get(
                                        "versionStartIncluding"
                                    ),
                                    "versionStartExcluding": m.get(
                                        "versionStartExcluding"
                                    ),
                                    "versionEndIncluding": m.get(
                                        "versionEndIncluding"
                                    ),
                                    "versionEndExcluding": m.get(
                                        "versionEndExcluding"
                                    ),
                                }
                            )

                if cve_id in merged:
                    existing = merged[cve_id]
                    if "NVD" not in existing["sources"]:
                        existing["sources"].append("NVD")
                    existing["cpe_ranges"].extend(cpe_ranges)
                    if score is not None and (
                        existing["cvss_score"] is None
                        or float(score) > float(existing["cvss_score"])
                    ):
                        existing["cvss_score"] = float(score)
                        existing["cvss_vector"] = vector or existing["cvss_vector"]
                    if SEVERITY_RANK.get(severity, 0) > SEVERITY_RANK.get(
                        existing["severity"], 0
                    ):
                        existing["severity"] = severity
                    if desc_text and (
                        not existing["description"]
                        or existing["description"].lower().startswith("component:")
                    ):
                        existing["description"] = _clean_markdown_text(desc_text, max_len=420)
                else:
                    # Only include NVD-only entries that explicitly reference esp-idf CPEs
                    # (filters out unrelated sub-driver CVEs like usb_host_hid_driver)
                    if not cpe_ranges:
                        continue
                    title = desc_text.split(".")[0].strip() if desc_text else cve_id
                    if len(title) > 130:
                        title = title[:127].rstrip() + "..."
                    merged[cve_id] = {
                        "id": cve_id,
                        "cve_id": cve_id,
                        "ghsa_id": None,
                        "title": title,
                        "description": (
                            desc_text[:497].rstrip() + "..."
                            if len(desc_text) > 500
                            else desc_text
                        ),
                        "severity": severity,
                        "cvss_score": float(score) if score is not None else None,
                        "cvss_vector": vector,
                        "component": "ESP-IDF",
                        "published_at": cve.get("published") or "",
                        "github_url": None,
                        "nvd_url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                        "sources": ["NVD"],
                        "branch_ranges": [],
                        "cpe_ranges": cpe_ranges,
                    }
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"NVD API: {exc}")

        if not merged and warnings:
            raise RuntimeError("; ".join(warnings))

        items = list(merged.values())
        items.sort(
            key=lambda x: (
                SEVERITY_RANK.get(x.get("severity", "UNKNOWN"), 0),
                x.get("cvss_score") or 0.0,
                x.get("published_at") or "",
            ),
            reverse=True,
        )

        now_local = datetime.now()
        return {
            "items": items,
            "total": len(items),
            "ghsa_count": ghsa_count,
            "nvd_count": nvd_count,
            "synced_at": now_local.isoformat(timespec="seconds"),
            "synced_at_display": now_local.strftime("%d/%m/%Y %H:%M:%S"),
            "stale": bool(warnings),
            "warning": "; ".join(warnings) if warnings else None,
        }

    def find_vulnerabilities_for_version(
        self, version_str: Optional[str], force_refresh: bool = False
    ) -> Dict[str, Any]:
        """Find all known ESP-IDF vulnerabilities affecting a given ESP-IDF version."""
        catalog = self.get_catalog(force_refresh=force_refresh)
        device_ver = parse_version_tuple(version_str)

        if device_ver is None:
            return {
                "version_parsed": None,
                "vulnerabilities": [],
                "severity_counts": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0},
                "note": (
                    "No se pudo interpretar una versión semántica de ESP-IDF "
                    f"a partir de '{version_str or ''}'."
                ),
                "catalog_total": catalog.get("total", 0),
                "catalog_synced_at": catalog.get("synced_at_display"),
            }

        matched: List[Dict[str, Any]] = []
        counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}

        for item in catalog.get("items", []):
            is_match = False
            matched_range_desc = ""
            patched_in: Optional[str] = None
            matched_component = item.get("component") or "ESP-IDF"

            # 1. Check GHSA branch ranges
            for br in item.get("branch_ranges", []):
                ok, patch_str = _matches_ghsa_range(device_ver, br)
                if ok:
                    is_match = True
                    matched_range_desc = f"<= {br.get('raw_range')}"
                    patched_in = patch_str
                    if br.get("component"):
                        matched_component = br["component"]
                    break

            # 2. Check NVD CPE ranges if not yet matched
            if not is_match:
                for cpe in item.get("cpe_ranges", []):
                    ok, patch_str = _matches_cpe_range(device_ver, cpe)
                    if ok:
                        is_match = True
                        parts = []
                        if cpe.get("versionStartIncluding"):
                            parts.append(f">= {cpe['versionStartIncluding']}")
                        if cpe.get("versionStartExcluding"):
                            parts.append(f"> {cpe['versionStartExcluding']}")
                        if cpe.get("versionEndIncluding"):
                            parts.append(f"<= {cpe['versionEndIncluding']}")
                        if cpe.get("versionEndExcluding"):
                            parts.append(f"< {cpe['versionEndExcluding']}")
                        if not parts and cpe.get("exact_version"):
                            parts.append(f"<= {cpe['exact_version']}")
                        matched_range_desc = " ".join(parts)
                        patched_in = patch_str
                        break

            if is_match:
                sev = item.get("severity", "UNKNOWN")
                if sev in counts:
                    counts[sev] += 1
                matched.append(
                    {
                        "id": item["id"],
                        "cve_id": item.get("cve_id"),
                        "ghsa_id": item.get("ghsa_id"),
                        "title": item.get("title"),
                        "description": item.get("description"),
                        "severity": sev,
                        "cvss_score": item.get("cvss_score"),
                        "cvss_vector": item.get("cvss_vector"),
                        "component": matched_component,
                        "affected_range": matched_range_desc,
                        "patched_in": patched_in,
                        "published_at": item.get("published_at"),
                        "sources": item.get("sources", []),
                        "github_url": item.get("github_url"),
                        "nvd_url": item.get("nvd_url"),
                    }
                )

        matched.sort(
            key=lambda x: (
                SEVERITY_RANK.get(x.get("severity", "UNKNOWN"), 0),
                x.get("cvss_score") or 0.0,
                x.get("published_at") or "",
            ),
            reverse=True,
        )

        note = None
        if device_ver < (2, 0, 0):
            note = (
                f"La versión reportada ('{version_str}') es menor que v2.0.0; "
                "asegúrate de reportar la versión de ESP-IDF (ej. v5.3.1 o usando esp_get_idf_version())."
            )
        elif not matched:
            note = (
                f"No se encontraron vulnerabilidades registradas en GitHub Advisories ni NVD "
                f"para la versión v{device_ver[0]}.{device_ver[1]}.{device_ver[2]}."
            )

        return {
            "version_parsed": f"v{device_ver[0]}.{device_ver[1]}.{device_ver[2]}",
            "vulnerabilities": matched,
            "severity_counts": counts,
            "note": note,
            "catalog_total": catalog.get("total", 0),
            "catalog_synced_at": catalog.get("synced_at_display"),
        }
