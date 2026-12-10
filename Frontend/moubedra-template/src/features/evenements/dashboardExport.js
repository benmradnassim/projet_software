function csvCell(value) {
  let text = String(value ?? "");
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) {
    text = `'${text}`;
  }
  return `"${text.replace(/"/g, '""')}"`;
}

function downloadBlob(filename, content, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.style.display = "none";
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function fmtDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("fr-TN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function fmtNow() {
  return new Date().toLocaleString("fr-TN", {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function exportParticipantCsv(data) {
  const headers = ["Titre", "Date", "Ville", "Type", "Statut demande", "Statut événement", "Raison"];
  const rows = (data?.evenements || []).map((e) => [
    csvCell(e.titre),
    csvCell(fmtDate(e.date_evenement)),
    csvCell(e.ville),
    csvCell(e.type_label || e.type),
    csvCell(e.statut),
    csvCell(e.evenement_statut),
    csvCell(e.raison),
  ]);
  const csv = ["\uFEFF" + headers.map(csvCell).join(";"), ...rows.map((r) => r.join(";"))].join("\r\n");
  downloadBlob("mes-participations.csv", csv, "text/csv;charset=utf-8;");
}

export function exportOrganizerCsv(data) {
  const headers = [
    "Titre",
    "Ville",
    "Date",
    "Statut",
    "Participants",
    "Places totales",
    "Places prises (%)",
    "En attente",
  ];
  const rows = (data?.top_evenements || []).map((e) => [
    csvCell(e.titre),
    csvCell(e.ville),
    csvCell(fmtDate(e.date_evenement)),
    csvCell(e.statut),
    csvCell(e.nb_participants ?? 0),
    csvCell(e.capacite ?? 0),
    csvCell(e.taux_remplissage ?? 0),
    csvCell(e.en_attente ?? 0),
  ]);
  const csv = ["\uFEFF" + headers.map(csvCell).join(";"), ...rows.map((r) => r.join(";"))].join("\r\n");
  downloadBlob("dashboard-evenements-organisateur.csv", csv, "text/csv;charset=utf-8;");
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function openPrintWindow(title, bodyHtml) {
  const win = window.open("", "_blank", "width=900,height=1100");
  if (!win) return false;
  win.opener = null;
  win.document.title = title;
  win.document.write(`<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <title>${escapeHtml(title)}</title>
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 36px 40px;
      font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
      color: #1f2a37;
      background: #fff;
    }
    .brand {
      display: flex; justify-content: space-between; align-items: flex-end;
      border-bottom: 2px solid #1f3a6b; padding-bottom: 14px; margin-bottom: 22px;
    }
    .brand h1 { margin: 0; font-size: 22px; color: #1f3a6b; letter-spacing: -0.02em; }
    .brand p { margin: 4px 0 0; color: #5b6777; font-size: 13px; }
    .meta { text-align: right; color: #5b6777; font-size: 12.5px; }
    .insight {
      background: #eef3fb; border: 1px solid #d5e0f0; border-radius: 12px;
      padding: 14px 16px; margin-bottom: 18px;
    }
    .insight strong { display: block; color: #1f3a6b; margin-bottom: 4px; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 20px; }
    .kpi {
      border: 1px solid #e3e8ef; border-radius: 12px; padding: 12px 14px; background: #f8faf8;
    }
    .kpi span { display: block; color: #5b6777; font-size: 12px; margin-bottom: 6px; }
    .kpi b { font-size: 22px; color: #1f3a6b; }
    h2 { font-size: 15px; color: #1f3a6b; margin: 0 0 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { border-bottom: 1px solid #e5e9ef; padding: 9px 8px; text-align: left; vertical-align: top; }
    th { color: #5b6777; font-weight: 600; background: #f7f8fa; }
    .alerts { margin-top: 18px; }
    .alert { padding: 8px 12px; border-radius: 8px; background: #f4f6f8; margin-bottom: 6px; font-size: 12.5px; }
    .footer {
      margin-top: 28px; padding-top: 12px; border-top: 1px solid #e5e9ef;
      color: #7a8696; font-size: 11.5px; display: flex; justify-content: space-between;
    }
    @media print {
      body { padding: 16px; }
      .no-print { display: none !important; }
      table { page-break-inside: auto; }
      tr { page-break-inside: avoid; page-break-after: auto; }
      thead { display: table-header-group; }
      @page { margin: 14mm; }
    }
  </style>
</head>
<body>
  ${bodyHtml}
  <div class="no-print" style="margin-top:20px;text-align:right">
    <button onclick="window.print()" style="padding:10px 16px;border:0;border-radius:10px;background:#1f3a6b;color:#fff;font-weight:600;cursor:pointer">
      Enregistrer en PDF
    </button>
  </div>
  <script>
    window.addEventListener("load", () => setTimeout(() => window.print(), 250));
  </script>
</body>
</html>`);
  win.document.close();
  return true;
}

export function exportParticipantPdf(data, insight) {
  const rows = (data?.evenements || [])
    .map((e) => `<tr>
      <td>${escapeHtml(e.titre || "—")}</td>
      <td>${escapeHtml(fmtDate(e.date_evenement))}</td>
      <td>${escapeHtml(e.ville || "—")}</td>
      <td>${escapeHtml(e.type_label || e.type || "—")}</td>
      <td>${escapeHtml(e.statut || "—")}</td>
    </tr>`)
    .join("");

  const body = `
    <div class="brand">
      <div>
        <h1>moubedra</h1>
        <p>Vue d’ensemble — Mes participations</p>
      </div>
      <div class="meta">Généré le ${fmtNow()}</div>
    </div>
    <div class="insight">
      <strong>${escapeHtml(insight?.title || "Résumé")}</strong>
      ${escapeHtml(insight?.text || "")}
    </div>
    <div class="kpis">
      <div class="kpi"><span>En attente</span><b>${data.en_attente ?? 0}</b></div>
      <div class="kpi"><span>Confirmées</span><b>${data.acceptees ?? 0}</b></div>
      <div class="kpi"><span>À venir</span><b>${data.a_venir ?? 0}</b></div>
      <div class="kpi"><span>Acceptation</span><b>${data.taux_acceptation ?? 0}%</b></div>
    </div>
    <h2>Mes demandes</h2>
    <table>
      <thead>
        <tr><th>Événement</th><th>Date</th><th>Ville</th><th>Type</th><th>Statut</th></tr>
      </thead>
      <tbody>${rows || `<tr><td colspan="5">Aucune demande</td></tr>`}</tbody>
    </table>
    <div class="footer">
      <span>Export personnel · Moubedra Événements</span>
      <span>${data.total || 0} demande(s)</span>
    </div>`;

  return openPrintWindow("Mes participations — Moubedra", body);
}

export function exportOrganizerPdf(data, insight) {
  const rows = (data?.top_evenements || [])
    .map((e) => `<tr>
      <td>${escapeHtml(e.titre || "—")}</td>
      <td>${escapeHtml(fmtDate(e.date_evenement))}</td>
      <td>${escapeHtml(e.ville || "—")}</td>
      <td>${escapeHtml(`${e.nb_participants ?? 0}/${e.capacite ?? 0}`)}</td>
      <td>${escapeHtml(`${e.taux_remplissage ?? 0}%`)}</td>
      <td>${escapeHtml(e.en_attente ?? 0)}</td>
      <td>${escapeHtml(e.statut || "—")}</td>
    </tr>`)
    .join("");

  const alerts = (data?.alertes || [])
    .slice(0, 3)
    .map((a) => `<div class="alert">${escapeHtml(a.message)}</div>`)
    .join("");

  const body = `
    <div class="brand">
      <div>
        <h1>moubedra</h1>
        <p>Vue d’ensemble — Espace organisateur</p>
      </div>
      <div class="meta">Généré le ${fmtNow()}</div>
    </div>
    <div class="insight">
      <strong>${escapeHtml(insight?.title || "Résumé")}</strong>
      ${escapeHtml(insight?.text || "")}
    </div>
    <div class="kpis">
      <div class="kpi"><span>À valider</span><b>${data.demandes_en_attente ?? 0}</b></div>
      <div class="kpi"><span>Places prises</span><b>${data.taux_remplissage ?? 0}%</b></div>
      <div class="kpi"><span>Participants</span><b>${data.participants_acceptes ?? 0}</b></div>
      <div class="kpi"><span>Actifs</span><b>${data.evenements_actifs ?? data.planifies ?? 0}</b></div>
    </div>
    <h2>Remplissage par événement</h2>
    <table>
      <thead>
        <tr>
          <th>Événement</th><th>Date</th><th>Ville</th>
          <th>Places</th><th>%</th><th>En attente</th><th>Statut</th>
        </tr>
      </thead>
      <tbody>${rows || `<tr><td colspan="7">Aucun événement</td></tr>`}</tbody>
    </table>
    ${alerts ? `<div class="alerts"><h2>Points d’attention</h2>${alerts}</div>` : ""}
    <div class="footer">
      <span>Export organisateur · Moubedra Événements</span>
      <span>${data.total_evenements || 0} événement(s)</span>
    </div>`;

  return openPrintWindow("Dashboard organisateur — Moubedra", body);
}
