// Export CSV des dons reçus (ouvrable directement dans Excel : BOM UTF-8 et « ; »).

function csvCell(value) {
  let text = String(value ?? '');
  // Empêche Excel d'interpréter une cellule comme une formule (injection CSV).
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function dateCsv(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString('fr-TN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// Montant au format français (virgule décimale) pour qu'Excel le lise comme un nombre.
const montantCsv = (montant) => (montant == null || montant === '' ? '' : Number(montant).toFixed(3).replace('.', ','));

export function donsVersCsv(dons, { modes = {}, statuts = {} } = {}) {
  const entetes = ['N°', 'Date', 'Donateur', 'Campagne', 'Mode de paiement', 'Montant (TND)', 'Statut', 'Référence'];
  const lignes = dons.map((d) => [
    d.id,
    dateCsv(d.date_don),
    d.donateur_nom,
    d.campagne_titre,
    modes[d.mode_paiement] ?? d.mode_paiement,
    montantCsv(d.montant),
    statuts[d.statut] ?? d.statut,
    d.reference_paiement,
  ]);
  return '﻿' + [entetes, ...lignes].map((l) => l.map(csvCell).join(';')).join('\r\n');
}

export function telechargerCsvDons(dons, options) {
  const blob = new Blob([donsVersCsv(dons, options)], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const lien = document.createElement('a');
  lien.href = url;
  lien.download = `dons-recus-${new Date().toISOString().slice(0, 10)}.csv`;
  lien.style.display = 'none';
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}
