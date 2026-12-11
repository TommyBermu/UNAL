(() => {
  "use strict";

  const state = {
    githubLatest: null,
    devices: [],
    history: [],
    endpointInfo: null,
    selectedReport: null,
    selectedDeviceId: null,
    sse: null,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDate(iso) {
    if (!iso) return "--";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString("es-ES", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  }

  function truncateHash(hash) {
    if (!hash) return "--";
    if (hash.length <= 22) return hash;
    return `${hash.slice(0, 12)}...${hash.slice(-8)}`;
  }

  function showToast(message, variant = "info") {
    const container = $("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${variant}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function copyText(text, btn) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      if (btn) {
        const orig = btn.textContent;
        btn.textContent = "Copiado";
        setTimeout(() => {
          btn.textContent = orig;
        }, 1200);
      }
    } catch {
      showToast("No se pudo copiar al portapapeles.", "danger");
    }
  }

  // -------------------------------------------------------------------------
  // 1. Referencia oficial en GitHub
  // -------------------------------------------------------------------------
  function renderGitHub() {
    const gh = state.githubLatest;
    if (!gh) return;

    $("gh-version-badge").textContent = gh.tag_name || "--";
    $("gh-published-at").textContent = gh.published_at
      ? `Publicado el ${formatDate(gh.published_at)}`
      : "";
    $("gh-release-link").href =
      gh.html_url || "https://github.com/espressif/esp-idf/releases/latest";
    $("gh-commit-sha").textContent = gh.commit_sha || "No disponible";
    $("gh-sha256").textContent = gh.release_sha256 || "--";

    if (state.endpointInfo && state.endpointInfo.lan_url) {
      $("endpoint-hint").textContent = `POST ${state.endpointInfo.lan_url}`;
    }

    const banner = $("warning-banner");
    if (gh.warning) {
      banner.textContent = gh.warning;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }

  // -------------------------------------------------------------------------
  // 2. Selector de dispositivos (solo si hay >1) y comparación lado a lado
  // -------------------------------------------------------------------------
  function renderDeviceTabs() {
    const wrap = $("device-tabs");
    if (state.devices.length <= 1) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    wrap.innerHTML = state.devices
      .map((dev) => {
        const active =
          state.selectedReport && state.selectedReport.device_id === dev.device_id
            ? "active"
            : "";
        const isOk = dev.status === "ACTUALIZADO";
        return `
          <button class="device-tab ${active}" type="button" data-device-id="${escapeHtml(dev.device_id)}">
            <span class="mono">${escapeHtml(dev.device_id)}</span>
            <span class="status-badge ${isOk ? "ok" : "outdated"}">${escapeHtml(dev.status)}</span>
          </button>`;
      })
      .join("");

    wrap.querySelectorAll(".device-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        const found = state.devices.find((d) => d.device_id === btn.dataset.deviceId);
        if (found) {
          state.selectedReport = found;
          state.selectedDeviceId = found.device_id;
          renderAllDataPanels();
        }
      });
    });
  }

  function renderComparison() {
    const report = state.selectedReport;
    const emptyEl = $("comparison-empty");
    const contentEl = $("comparison-content");
    const tsEl = $("comparison-timestamp");

    if (!report) {
      emptyEl.classList.remove("hidden");
      contentEl.classList.add("hidden");
      tsEl.classList.add("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    contentEl.classList.remove("hidden");
    tsEl.classList.remove("hidden");
    tsEl.textContent = report.received_at_display || "--";

    const isOk = report.status === "ACTUALIZADO";
    $("verdict-banner").className = `verdict-banner ${isOk ? "ok" : "outdated"}`;
    const badge = $("verdict-badge");
    badge.className = `status-badge ${isOk ? "ok" : "outdated"}`;
    badge.textContent = report.status;

    $("verdict-device-id").textContent = report.device_id;
    $("verdict-version").textContent = report.firmware_version;
    $("verdict-reason").textContent = report.status_reason || "";

    const devHash = (report.device_sha256 || "").trim();
    $("cmp-device-hash").textContent = devHash || "--";

    const isCommitHash =
      report.hash_match_type === "commit_sha" ||
      (/^[0-9a-f]{7,40}$/i.test(devHash) && devHash.length <= 40) ||
      devHash === "unknown";

    if (isCommitHash && report.latest_commit_sha) {
      $("cmp-device-hash-label").textContent = "Hash Commit ESP-IDF enviado por el ESP32";
      $("cmp-github-hash-label").textContent = `Hash Commit Git oficial (${report.latest_version || "GitHub"})`;
      $("cmp-github-hash").textContent = report.latest_commit_sha;
    } else if (
      report.hash_match_type === "commit_sha256" &&
      state.githubLatest &&
      state.githubLatest.commit_sha256
    ) {
      $("cmp-device-hash-label").textContent = "SHA-256 del Commit enviado por el ESP32";
      $("cmp-github-hash-label").textContent = `SHA-256 del Commit oficial (${report.latest_version || "GitHub"})`;
      $("cmp-github-hash").textContent = state.githubLatest.commit_sha256;
    } else {
      $("cmp-device-hash-label").textContent = "Hash enviado por el ESP32";
      $("cmp-github-hash-label").textContent = `SHA-256 oficial (${report.latest_version || "GitHub"})`;
      $("cmp-github-hash").textContent = report.latest_sha256 || report.latest_commit_sha || "--";
    }

    const op = $("diff-operator");
    op.textContent = report.hash_match ? "=" : "≠";
    op.className = `diff-operator ${report.hash_match ? "match" : ""}`;
  }

  // -------------------------------------------------------------------------
  // 3. Vulnerabilidades o Cambios entre versiones
  // -------------------------------------------------------------------------
  function translateSection(rawTitle) {
    const t = (rawTitle || "").toLowerCase();
    if (t.includes("security")) return { label: "Correcciones de seguridad", cls: "security" };
    if (t.includes("breaking")) return { label: "Cambios incompatibles", cls: "breaking" };
    if (t.includes("enhancement")) return { label: "Mejoras principales", cls: "" };
    if (t.includes("feature")) return { label: "Nuevas funcionalidades", cls: "" };
    if (t.includes("bug") || t.includes("fix")) return { label: "Correcciones", cls: "" };
    if (t.includes("known")) return { label: "Problemas conocidos", cls: "breaking" };
    return { label: rawTitle || "Cambios", cls: "" };
  }

  function renderChangelog(report) {
    const cl = report.changelog || {};
    const fromVer = cl.from_version || report.parsed_version || report.firmware_version;
    const toVer = cl.to_version || report.latest_version || "GitHub";
    const releases = Array.isArray(cl.releases) ? cl.releases : [];
    const commits = Array.isArray(cl.commits) ? cl.commits : [];

    $("vuln-eyebrow").textContent = "Cambios de versión en GitHub";
    $("vuln-heading").textContent = `Cambios de ${fromVer} a ${toVer}`;

    const commitsInfo = cl.total_commits ? ` (${cl.total_commits} commits de diferencia)` : "";
    const diffBtn = cl.compare_url
      ? `<a class="link-btn" href="${escapeHtml(cl.compare_url)}" target="_blank" rel="noopener noreferrer">Ver diff en GitHub ↗</a>`
      : "";

    const releasesHtml = releases.length
      ? `<div class="release-list">
          ${releases
            .map((rel) => {
              const sections = Array.isArray(rel.sections) ? rel.sections : [];
              const secsHtml = sections.length
                ? sections
                    .map((sec) => {
                      const tr = translateSection(sec.title);
                      const items = sec.items || [];
                      const headItems = items.slice(0, 6);
                      const restItems = items.slice(6);
                      const moreHtml = restItems.length
                        ? `<details class="more-box">
                             <summary>Ver ${restItems.length} cambio(s) más</summary>
                             <ul class="change-list">${restItems.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>
                           </details>`
                        : "";
                      return `
                        <div class="change-section">
                          <span class="section-tag ${tr.cls}">${escapeHtml(tr.label)} (${items.length})</span>
                          <ul class="change-list">${headItems.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>
                          ${moreHtml}
                        </div>`;
                    })
                    .join("")
                : `<p class="muted">Sin lista de cambios en las notas del release.</p>`;

              return `
                <article class="release-card">
                  <div class="release-head">
                    <div class="title-inline">
                      <span class="version-pill">${escapeHtml(rel.tag_name)}</span>
                      <span class="muted">${escapeHtml(formatDate(rel.published_at))}</span>
                    </div>
                    ${
                      rel.html_url
                        ? `<a class="ext-link" href="${escapeHtml(rel.html_url)}" target="_blank" rel="noopener noreferrer">Notas en GitHub ↗</a>`
                        : ""
                    }
                  </div>
                  ${secsHtml}
                </article>`;
            })
            .join("")}
        </div>`
      : `<div class="empty-state"><p>No se encontraron releases intermedios para mostrar.</p></div>`;

    const commitsHtml = commits.length
      ? `<details class="more-box" style="margin-top:12px;">
           <summary>Ver últimos ${commits.length} commits (${escapeHtml(fromVer)} → ${escapeHtml(toVer)})</summary>
           <ul class="commits-list">
             ${commits
               .map(
                 (c) => `<li>
                   <a class="ext-link mono" href="${escapeHtml(c.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.sha)}</a>
                   <span>${escapeHtml(c.message)}</span>
                 </li>`
               )
               .join("")}
           </ul>
         </details>`
      : "";

    return `
      <div class="changelog-banner">
        <p>No se detectaron vulnerabilidades CVE para <strong>${escapeHtml(fromVer)}</strong>. Cambios publicados hasta <strong>${escapeHtml(toVer)}</strong>${escapeHtml(commitsInfo)}:</p>
        ${diffBtn}
      </div>
      ${releasesHtml}
      ${commitsHtml}`;
  }

  function renderVulnerabilitiesOrChanges() {
    const report = state.selectedReport;
    const container = $("vuln-container");
    const sevSummary = $("vuln-severity-summary");

    if (!report) {
      sevSummary.classList.add("hidden");
      $("vuln-eyebrow").textContent = "Seguridad / Cambios de versión";
      $("vuln-heading").textContent = "Vulnerabilidades de la versión";
      container.innerHTML = `<div class="empty-state"><p>Si el dispositivo está <strong>DESACTUALIZADO</strong>, aquí se listarán sus vulnerabilidades CVE o los cambios hacia la última versión.</p></div>`;
      return;
    }

    if (report.status === "ACTUALIZADO") {
      sevSummary.classList.add("hidden");
      $("vuln-eyebrow").textContent = "Estado de seguridad";
      $("vuln-heading").textContent = `Sin vulnerabilidades pendientes (${report.firmware_version})`;
      container.innerHTML = `<div class="safe-box">El dispositivo ${escapeHtml(report.device_id)} coincide con el hash oficial de la última versión (${escapeHtml(report.latest_version)}).</div>`;
      return;
    }

    const vulns = Array.isArray(report.vulnerabilities) ? report.vulnerabilities : [];
    if (!vulns.length) {
      sevSummary.classList.add("hidden");
      container.innerHTML = renderChangelog(report);
      return;
    }

    const counts = report.severity_counts || {};
    $("vuln-eyebrow").textContent = "GitHub Security Advisories + NIST NVD";
    $("vuln-heading").textContent = `Vulnerabilidades detectadas en ${report.parsed_version || report.firmware_version} (${vulns.length})`;
    $("sev-cnt-critical").textContent = counts.CRITICAL || 0;
    $("sev-cnt-high").textContent = counts.HIGH || 0;
    $("sev-cnt-medium").textContent = counts.MEDIUM || 0;
    $("sev-cnt-low").textContent = counts.LOW || 0;
    sevSummary.classList.remove("hidden");

    const sevLabels = {
      CRITICAL: "Crítica",
      HIGH: "Alta",
      MEDIUM: "Media",
      LOW: "Baja",
      UNKNOWN: "Sin clasificar",
    };

    container.innerHTML = `
      <div class="vuln-list">
        ${vulns
          .map((v) => {
            const sev = v.severity || "UNKNOWN";
            const score =
              v.cvss_score !== null && v.cvss_score !== undefined
                ? ` · CVSS ${Number(v.cvss_score).toFixed(1)}`
                : "";
            return `
              <article class="vuln-item sev-${escapeHtml(sev)}">
                <div class="vuln-head">
                  <span class="vuln-id">${escapeHtml(v.cve_id || v.id)}</span>
                  <span class="sev-tag ${escapeHtml(sev)}">${escapeHtml(sevLabels[sev] || sev)}${escapeHtml(score)}</span>
                </div>
                <h3 class="vuln-title">${escapeHtml(v.title || v.id)}</h3>
                <p class="vuln-desc">${escapeHtml(v.description || "")}</p>
                <div class="vuln-foot">
                  <span>Componente: <strong>${escapeHtml(v.component || "ESP-IDF")}</strong></span>
                  ${v.patched_in ? `<span class="patch-pill">Parcheado en ${escapeHtml(v.patched_in)}</span>` : ""}
                  ${v.github_url ? `<a class="ext-link" href="${escapeHtml(v.github_url)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>` : ""}
                  ${v.nvd_url ? `<a class="ext-link" href="${escapeHtml(v.nvd_url)}" target="_blank" rel="noopener noreferrer">NVD ↗</a>` : ""}
                </div>
              </article>`;
          })
          .join("")}
      </div>`;
  }

  // -------------------------------------------------------------------------
  // 4. Historial de comparaciones
  // -------------------------------------------------------------------------
  function renderHistory() {
    const tbody = $("history-tbody");
    $("history-count-label").textContent = `${state.history.length} registro(s)`;

    if (!state.history.length) {
      tbody.innerHTML = `<tr class="empty-row"><td colspan="6">Sin reportes registrados todavía.</td></tr>`;
      return;
    }

    tbody.innerHTML = state.history
      .map((row) => {
        const isOk = row.status === "ACTUALIZADO";
        const selected = state.selectedReport && state.selectedReport.id === row.id ? "selected-row" : "";
        const resultText = isOk
          ? "Al día"
          : row.vuln_count > 0
            ? `${row.vuln_count} CVE(s)`
            : "0 CVE · Ver cambios";

        return `
          <tr class="${selected}" data-report-id="${row.id}">
            <td class="mono">${escapeHtml(row.received_at_display)}</td>
            <td><strong>${escapeHtml(row.device_id)}</strong></td>
            <td class="mono">${escapeHtml(row.firmware_version)}</td>
            <td class="mono" title="${escapeHtml(row.device_sha256)}">${escapeHtml(truncateHash(row.device_sha256))}</td>
            <td><span class="status-badge ${isOk ? "ok" : "outdated"}">${escapeHtml(row.status)}</span></td>
            <td>${escapeHtml(resultText)}</td>
          </tr>`;
      })
      .join("");

    tbody.querySelectorAll("tr[data-report-id]").forEach((tr) => {
      tr.addEventListener("click", () => inspectReport(Number(tr.dataset.reportId)));
    });
  }

  function renderAllDataPanels() {
    renderDeviceTabs();
    renderComparison();
    renderVulnerabilitiesOrChanges();
    renderHistory();
  }

  async function inspectReport(reportId) {
    try {
      const resp = await fetch(`/api/reports/${reportId}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const detail = await resp.json();
      state.selectedReport = detail;
      state.selectedDeviceId = detail.device_id;
      renderAllDataPanels();
    } catch (err) {
      showToast(`No se pudo cargar el reporte: ${err.message}`, "danger");
    }
  }

  // -------------------------------------------------------------------------
  // Carga inicial y SSE en tiempo real
  // -------------------------------------------------------------------------
  async function loadInitialState() {
    try {
      const resp = await fetch("/api/state");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();

      state.githubLatest = data.github_latest;
      state.devices = data.devices || [];
      state.history = data.history || [];
      state.endpointInfo = data.endpoint_info;

      if (state.devices.length) {
        const existing = state.selectedDeviceId
          ? state.devices.find((d) => d.device_id === state.selectedDeviceId)
          : null;
        state.selectedReport = existing || state.devices[0];
        state.selectedDeviceId = state.selectedReport.device_id;
      } else {
        state.selectedReport = null;
        state.selectedDeviceId = null;
      }

      renderGitHub();
      renderAllDataPanels();
    } catch (err) {
      showToast(`Error conectando con el servidor: ${err.message}`, "danger");
    }
  }

  function connectSSE() {
    if (state.sse) state.sse.close();
    const pill = $("live-pill");
    const pillText = $("live-pill-text");

    const source = new EventSource("/api/stream");
    state.sse = source;

    source.addEventListener("connected", () => {
      pill.className = "live-pill connected";
      pillText.textContent = "En vivo";
    });

    source.addEventListener("new_report", (evt) => {
      try {
        const { report } = JSON.parse(evt.data);
        if (!report) return;
        state.selectedReport = report;
        state.selectedDeviceId = report.device_id;
        state.history = [report, ...state.history.filter((r) => r.id !== report.id)].slice(0, 100);
        state.devices = [report, ...state.devices.filter((d) => d.device_id !== report.device_id)];
        renderAllDataPanels();

        const isOk = report.status === "ACTUALIZADO";
        showToast(
          `${report.device_id}: ${report.status} (${report.received_at_display})`,
          isOk ? "ok" : "danger"
        );
      } catch (err) {
        console.error(err);
      }
    });

    source.addEventListener("sync_updated", (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (data.github_latest) {
          state.githubLatest = data.github_latest;
          renderGitHub();
        }
      } catch {
        // ignore
      }
    });

    source.addEventListener("history_cleared", () => {
      loadInitialState();
    });

    source.onerror = () => {
      pill.className = "live-pill disconnected";
      pillText.textContent = "Reconectando...";
    };
  }

  function bindEvents() {
    document.querySelectorAll(".copy-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const el = $(btn.dataset.copyTarget);
        if (el) copyText(el.textContent.trim(), btn);
      });
    });

    $("btn-sync").addEventListener("click", async () => {
      const btn = $("btn-sync");
      btn.disabled = true;
      btn.textContent = "Sincronizando...";
      try {
        const resp = await fetch("/api/sync", { method: "POST" });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        state.githubLatest = data.github_latest;
        renderGitHub();
        showToast(`Sincronizado con GitHub (${data.github_latest.tag_name}).`, "ok");
      } catch (err) {
        showToast(`Error sincronizando: ${err.message}`, "danger");
      } finally {
        btn.disabled = false;
        btn.textContent = "Sincronizar GitHub";
      }
    });

    $("btn-clear-history").addEventListener("click", async () => {
      if (!state.history.length) return;
      if (!window.confirm("¿Borrar el historial de comparaciones?")) return;
      try {
        const resp = await fetch("/api/reports", { method: "DELETE" });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        await loadInitialState();
      } catch (err) {
        showToast(`Error limpiando historial: ${err.message}`, "danger");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    loadInitialState();
    connectSSE();
  });
})();
