"""GitHub ESP-IDF release & hash tracker service."""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

from services.storage import Storage

REPO_OWNER = "espressif"
REPO_NAME = "esp-idf"
GITHUB_API_BASE = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}"
CACHE_KEY = "github_espidf_latest_cache"
DEFAULT_TTL_SECONDS = 900  # 15 minutes

VERSION_RE = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?")


def parse_version_tuple(raw: Optional[str]) -> Optional[Tuple[int, int, int]]:
    """Extract semantic (major, minor, patch) tuple from strings like 'v5.3.1-dirty'."""
    if not raw:
        return None
    match = VERSION_RE.search(str(raw).strip())
    if not match:
        return None
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch)


def format_version_tuple(ver: Optional[Tuple[int, int, int]]) -> Optional[str]:
    if ver is None:
        return None
    return f"v{ver[0]}.{ver[1]}.{ver[2]}"


def normalize_hash(value: Optional[str]) -> str:
    """Normalize a hex hash string (strip whitespace, optional 'sha256:' prefix, lowercase)."""
    if not value:
        return ""
    cleaned = str(value).strip().lower()
    if cleaned.startswith("sha256:"):
        cleaned = cleaned[len("sha256:") :]
    return cleaned


def _strip_md_inline(text: str) -> str:
    """Strip inline Markdown tokens without stripping underscores inside C identifiers."""
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    cleaned = re.sub(r"[*`~]+", "", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_release_changes(body: str) -> Dict[str, Any]:
    """
    Extract human-readable summary and categorized change bullets from an
    Espressif ESP-IDF GitHub release body (e.g. '# Major changes' subsections).
    """
    if not body:
        return {"summary": "", "sections": []}

    lines = body.splitlines()

    # Extract short intro summary (first descriptive sentence before '# Obtaining')
    summary_parts: List[str] = []
    for line in lines:
        s = line.strip()
        if s.startswith("#"):
            break
        if not s or s.lower().startswith("documentation for idf"):
            continue
        summary_parts.append(_strip_md_inline(s))
        if len(summary_parts) >= 2:
            break
    summary = " ".join(summary_parts)

    # Locate the '# Major changes' or '# Changelog' / '# New features' area
    skip_headings = {
        "obtaining",
        "using eim",
        "using git",
        "download an archive",
        "changelog",
    }
    in_changes_area = False
    current_section: Optional[str] = None
    sections_map: Dict[str, List[str]] = {}
    section_order: List[str] = []
    in_code_block = False

    for raw_line in lines:
        line = raw_line.strip()
        if line.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not line:
            continue

        h_match = re.match(r"^(#{1,3})\s+(.+)$", line)
        if h_match:
            level = len(h_match.group(1))
            heading_text = _strip_md_inline(h_match.group(2))
            lower_h = heading_text.lower()

            if level == 1:
                if any(
                    kw in lower_h
                    for kw in ("major changes", "release notes", "highlights", "changes", "new features")
                ):
                    in_changes_area = True
                    current_section = heading_text
                elif lower_h == "changelog":
                    in_changes_area = True
                    current_section = "Cambios generales"
                else:
                    in_changes_area = False
                    current_section = None
                continue

            if in_changes_area:
                if any(lower_h.startswith(sk) for sk in skip_headings):
                    current_section = None
                else:
                    current_section = heading_text
            continue

        if not in_changes_area:
            continue

        bullet_match = re.match(r"^[-*•]\s+(.+)$", line)
        if bullet_match:
            item_text = _strip_md_inline(bullet_match.group(1))
            if not item_text or "this full changelog" in item_text.lower():
                continue
            sec_name = current_section or "Cambios destacados"
            if sec_name not in sections_map:
                sections_map[sec_name] = []
                section_order.append(sec_name)
            sections_map[sec_name].append(item_text)

    sections = [
        {"title": sec, "items": sections_map[sec]}
        for sec in section_order
        if sections_map.get(sec)
    ]
    return {"summary": summary, "sections": sections}


class GitHubReleaseService:
    """Fetches and caches the latest official ESP-IDF release and its hashes from GitHub."""

    def __init__(self, storage: Storage, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        self.storage = storage
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._memory_cache: Optional[Dict[str, Any]] = None
        self._last_fetched_ts: float = 0.0

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ESP-IDF-IoT-Monitor/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def get_latest_release(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Return latest ESP-IDF release info from memory cache, SQLite cache, or GitHub API."""
        with self._lock:
            now = time.time()
            if (
                not force_refresh
                and self._memory_cache is not None
                and (now - self._last_fetched_ts) < self.ttl_seconds
            ):
                return self._memory_cache

            try:
                fresh = self._fetch_from_github()
                self._memory_cache = fresh
                self._last_fetched_ts = now
                self.storage.set_json_cache(CACHE_KEY, fresh, fresh["synced_at"])
                return fresh
            except Exception as exc:  # noqa: BLE001
                cached = self._memory_cache or self.storage.get_json_cache(CACHE_KEY)
                if cached:
                    fallback = dict(cached)
                    fallback["stale"] = True
                    fallback["warning"] = (
                        f"Usando caché local (error al consultar GitHub: {exc})"
                    )
                    self._memory_cache = fallback
                    return fallback
                raise

    def _fetch_from_github(self) -> Dict[str, Any]:
        headers = self._headers()

        # 1. Fetch latest release metadata
        resp = requests.get(
            f"{GITHUB_API_BASE}/releases/latest", headers=headers, timeout=15
        )
        resp.raise_for_status()
        release = resp.json()

        tag_name: str = release.get("tag_name") or ""
        name: str = release.get("name") or tag_name
        published_at: str = release.get("published_at") or ""
        html_url: str = release.get("html_url") or (
            f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest"
        )

        # 2. Extract official SHA-256 asset digest (e.g. esp-idf-v6.1.1.zip)
        release_sha256 = ""
        asset_name = ""
        asset_download_url = ""
        for asset in release.get("assets", []):
            digest = normalize_hash(asset.get("digest"))
            if digest:
                release_sha256 = digest
                asset_name = asset.get("name") or ""
                asset_download_url = asset.get("browser_download_url") or ""
                if asset_name.endswith(".zip"):
                    break

        # 3. Resolve Git tag object SHA and dereferenced commit SHA
        tag_sha = ""
        commit_sha = ""
        if tag_name:
            ref_resp = requests.get(
                f"{GITHUB_API_BASE}/git/ref/tags/{tag_name}",
                headers=headers,
                timeout=15,
            )
            if ref_resp.status_code == 200:
                ref_data = ref_resp.json()
                obj = ref_data.get("object", {})
                obj_type = obj.get("type")
                obj_sha = normalize_hash(obj.get("sha"))
                if obj_type == "commit":
                    commit_sha = obj_sha
                    tag_sha = obj_sha
                elif obj_type == "tag":
                    tag_sha = obj_sha
                    tag_url = obj.get("url")
                    if tag_url:
                        tag_resp = requests.get(tag_url, headers=headers, timeout=15)
                        if tag_resp.status_code == 200:
                            tag_data = tag_resp.json()
                            commit_sha = normalize_hash(
                                tag_data.get("object", {}).get("sha")
                            )

        # 4. Also index recent official releases (hashes + parsed changelog notes)
        recent_releases: List[Dict[str, Any]] = []
        try:
            list_resp = requests.get(
                f"{GITHUB_API_BASE}/releases",
                params={"per_page": 50},
                headers=headers,
                timeout=15,
            )
            if list_resp.status_code == 200:
                for rel in list_resp.json():
                    if rel.get("draft"):
                        continue
                    r_tag = rel.get("tag_name") or ""
                    r_sha256 = ""
                    r_asset = ""
                    for a in rel.get("assets", []):
                        d = normalize_hash(a.get("digest"))
                        if d:
                            r_sha256 = d
                            r_asset = a.get("name") or ""
                            if r_asset.endswith(".zip"):
                                break
                    parsed_notes = parse_release_changes(rel.get("body") or "")
                    recent_releases.append(
                        {
                            "tag_name": r_tag,
                            "sha256": r_sha256,
                            "version_sha256": hashlib.sha256(
                                r_tag.encode("utf-8")
                            ).hexdigest()
                            if r_tag
                            else "",
                            "asset_name": r_asset,
                            "published_at": rel.get("published_at") or "",
                            "prerelease": bool(rel.get("prerelease")),
                            "html_url": rel.get("html_url") or "",
                            "summary": parsed_notes["summary"],
                            "sections": parsed_notes["sections"],
                        }
                    )
        except Exception:  # noqa: BLE001
            pass

        latest_parsed_notes = parse_release_changes(release.get("body") or "")

        version_string_sha256 = (
            hashlib.sha256(tag_name.encode("utf-8")).hexdigest() if tag_name else ""
        )
        commit_sha256 = (
            hashlib.sha256(commit_sha.encode("utf-8")).hexdigest() if commit_sha else ""
        )
        now_local = datetime.now()

        return {
            "repo": f"{REPO_OWNER}/{REPO_NAME}",
            "tag_name": tag_name,
            "name": name,
            "parsed_version": format_version_tuple(parse_version_tuple(tag_name)),
            "published_at": published_at,
            "html_url": html_url,
            "release_sha256": release_sha256,
            "asset_name": asset_name,
            "asset_download_url": asset_download_url,
            "commit_sha": commit_sha,
            "commit_sha256": commit_sha256,
            "tag_sha": tag_sha,
            "version_string_sha256": version_string_sha256,
            "summary": latest_parsed_notes["summary"],
            "sections": latest_parsed_notes["sections"],
            "recent_releases": recent_releases,
            "synced_at": now_local.isoformat(timespec="seconds"),
            "synced_at_display": now_local.strftime("%d/%m/%Y %H:%M:%S"),
            "stale": False,
            "warning": None,
        }

    def resolve_hash_to_known_release(
        self, device_hash: str, latest_info: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """Check if an incoming hash matches any known ESP-IDF release on GitHub."""
        norm = normalize_hash(device_hash)
        if not norm:
            return None

        info = latest_info or self.get_latest_release()

        # Check latest first
        if info.get("release_sha256") and norm == info["release_sha256"]:
            return {
                "tag_name": info["tag_name"],
                "match_type": "release_sha256",
                "is_latest": True,
            }
        if info.get("commit_sha") and (
            norm == info["commit_sha"]
            or (len(norm) >= 7 and info["commit_sha"].startswith(norm))
        ):
            return {
                "tag_name": info["tag_name"],
                "match_type": "commit_sha",
                "is_latest": True,
            }
        expected_commit_sha256 = info.get("commit_sha256") or (
            hashlib.sha256(info["commit_sha"].encode("utf-8")).hexdigest()
            if info.get("commit_sha")
            else ""
        )
        if expected_commit_sha256 and norm == expected_commit_sha256:
            return {
                "tag_name": info["tag_name"],
                "match_type": "commit_sha256",
                "is_latest": True,
            }
        if info.get("tag_sha") and norm == info["tag_sha"]:
            return {
                "tag_name": info["tag_name"],
                "match_type": "tag_sha",
                "is_latest": True,
            }
        if info.get("version_string_sha256") and norm == info["version_string_sha256"]:
            return {
                "tag_name": info["tag_name"],
                "match_type": "version_string_sha256",
                "is_latest": True,
            }

        # Check older indexed releases
        for rel in info.get("recent_releases", []):
            if rel.get("sha256") and norm == rel["sha256"]:
                return {
                    "tag_name": rel["tag_name"],
                    "match_type": "older_release_sha256",
                    "is_latest": rel["tag_name"] == info.get("tag_name"),
                }
            if rel.get("version_sha256") and norm == rel["version_sha256"]:
                return {
                    "tag_name": rel["tag_name"],
                    "match_type": "older_version_string_sha256",
                    "is_latest": rel["tag_name"] == info.get("tag_name"),
                }
        return None

    def _resolve_github_tag(
        self, version_str: Optional[str], recent_releases: List[Dict[str, Any]]
    ) -> Optional[str]:
        """Resolve a version string like 'v6.1.0' or '5.5.6-dirty' to an exact GitHub tag."""
        ver = parse_version_tuple(version_str)
        if ver is None:
            return None

        # Prefer an exact matching tag already indexed in GitHub releases
        for rel in recent_releases:
            r_ver = parse_version_tuple(rel.get("tag_name"))
            if r_ver == ver and not rel.get("prerelease"):
                return rel["tag_name"]

        # Espressif tags minor releases without '.0' (e.g. v6.1 instead of v6.1.0)
        if ver[2] == 0:
            return f"v{ver[0]}.{ver[1]}"
        return f"v{ver[0]}.{ver[1]}.{ver[2]}"

    def _fetch_compare_commits(
        self, base_tag: str, head_tag: str
    ) -> Dict[str, Any]:
        """Fetch commit comparison summary between two GitHub tags (cached in SQLite)."""
        cache_key = f"github_compare_{base_tag}__{head_tag}"
        cached = self.storage.get_json_cache(cache_key)
        if cached:
            return cached

        headers = self._headers()
        candidate_bases = [base_tag]
        ver = parse_version_tuple(base_tag)
        if ver and ver[2] == 0:
            alt = f"v{ver[0]}.{ver[1]}.{ver[2]}"
            if alt not in candidate_bases:
                candidate_bases.append(alt)

        for candidate in candidate_bases:
            try:
                resp = requests.get(
                    f"{GITHUB_API_BASE}/compare/{candidate}...{head_tag}",
                    headers=headers,
                    timeout=15,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                raw_commits = data.get("commits", []) or []
                highlights: List[Dict[str, Any]] = []
                # Take recent non-merge commits first; fallback to merge commits if needed
                non_merge = [
                    c
                    for c in reversed(raw_commits)
                    if not ((c.get("commit") or {}).get("message") or "").startswith("Merge ")
                ]
                chosen = non_merge[:18] if non_merge else list(reversed(raw_commits))[:18]
                for c in chosen:
                    commit_obj = c.get("commit") or {}
                    first_line = (commit_obj.get("message") or "").splitlines()[0].strip()
                    author_obj = commit_obj.get("author") or {}
                    highlights.append(
                        {
                            "sha": (c.get("sha") or "")[:8],
                            "message": first_line,
                            "date": author_obj.get("date") or "",
                            "url": c.get("html_url") or "",
                        }
                    )
                result = {
                    "base_tag": candidate,
                    "head_tag": head_tag,
                    "compare_url": data.get("html_url")
                    or f"https://github.com/{REPO_OWNER}/{REPO_NAME}/compare/{candidate}...{head_tag}",
                    "total_commits": int(data.get("total_commits") or data.get("ahead_by") or 0),
                    "ahead_by": int(data.get("ahead_by") or 0),
                    "commits": highlights,
                }
                self.storage.set_json_cache(
                    cache_key, result, datetime.now().isoformat(timespec="seconds")
                )
                return result
            except Exception:  # noqa: BLE001
                continue

        return {
            "base_tag": base_tag,
            "head_tag": head_tag,
            "compare_url": f"https://github.com/{REPO_OWNER}/{REPO_NAME}/compare/{base_tag}...{head_tag}",
            "total_commits": None,
            "ahead_by": None,
            "commits": [],
        }

    def get_changes_between_versions(
        self, from_version: Optional[str], to_version: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Return structured release notes and commit highlights between an outdated
        ESP-IDF version and the latest official GitHub release.
        """
        latest = self.get_latest_release()
        head_tag = to_version or latest.get("tag_name") or ""
        head_ver = parse_version_tuple(head_tag)
        from_ver = parse_version_tuple(from_version)
        recent = latest.get("recent_releases") or []

        # If existing cache pre-dates changelog extraction, refresh once to populate sections
        if latest.get("sections") is None or (recent and "sections" not in recent[0]):
            try:
                latest = self.get_latest_release(force_refresh=True)
                head_tag = to_version or latest.get("tag_name") or ""
                head_ver = parse_version_tuple(head_tag)
                recent = latest.get("recent_releases") or []
            except Exception:  # noqa: BLE001
                pass

        selected_releases: List[Dict[str, Any]] = []
        seen_tags = set()

        for rel in recent:
            if rel.get("prerelease"):
                continue
            r_tag = rel.get("tag_name") or ""
            r_ver = parse_version_tuple(r_tag)
            if not r_tag or r_ver is None or r_tag in seen_tags:
                continue
            if head_ver is not None and r_ver > head_ver:
                continue

            include = False
            if from_ver is None:
                include = r_tag == head_tag
            elif from_ver >= (head_ver or from_ver):
                include = r_tag == head_tag
            else:
                # Include newer patches on the same minor branch AND newer minor/major releases
                same_branch_newer = (r_ver[0], r_ver[1]) == (from_ver[0], from_ver[1]) and r_ver > from_ver
                newer_branch = (r_ver[0], r_ver[1]) > (from_ver[0], from_ver[1])
                include = same_branch_newer or newer_branch

            if include:
                seen_tags.add(r_tag)
                selected_releases.append(
                    {
                        "tag_name": r_tag,
                        "version_tuple": r_ver,
                        "published_at": rel.get("published_at") or "",
                        "html_url": rel.get("html_url") or "",
                        "summary": rel.get("summary") or "",
                        "sections": rel.get("sections") or [],
                    }
                )

        # Ensure the latest release is always included even if not in recent list
        if head_tag and head_tag not in seen_tags:
            selected_releases.append(
                {
                    "tag_name": head_tag,
                    "version_tuple": head_ver or (999, 0, 0),
                    "published_at": latest.get("published_at") or "",
                    "html_url": latest.get("html_url") or "",
                    "summary": latest.get("summary") or "",
                    "sections": latest.get("sections") or [],
                }
            )

        selected_releases.sort(key=lambda r: r["version_tuple"], reverse=True)

        # Keep latest release + up to 5 most relevant intermediate releases (preferring ones with notes)
        prioritized: List[Dict[str, Any]] = []
        for rel in selected_releases:
            if rel["tag_name"] == head_tag or rel["sections"]:
                prioritized.append(rel)
        if not prioritized:
            prioritized = selected_releases
        prioritized = prioritized[:6]

        for rel in prioritized:
            rel.pop("version_tuple", None)

        total_change_items = sum(
            len(sec.get("items", []))
            for rel in prioritized
            for sec in rel.get("sections", [])
        )

        # Fetch GitHub compare stats & commit highlights when base and head are distinct valid tags
        base_tag = self._resolve_github_tag(from_version, recent)
        compare_info: Dict[str, Any] = {
            "compare_url": latest.get("html_url") or "",
            "total_commits": None,
            "commits": [],
        }
        if base_tag and head_tag and base_tag != head_tag and from_ver and head_ver and from_ver < head_ver:
            compare_info = self._fetch_compare_commits(base_tag, head_tag)

        return {
            "from_version": base_tag or (from_version or "Desconocida"),
            "to_version": head_tag,
            "compare_url": compare_info.get("compare_url"),
            "total_commits": compare_info.get("total_commits"),
            "releases_count": len(prioritized),
            "total_change_items": total_change_items,
            "releases": prioritized,
            "commits": compare_info.get("commits", []),
        }
