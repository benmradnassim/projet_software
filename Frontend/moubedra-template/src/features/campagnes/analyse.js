/**
 * Analyse des performances des campagnes.
 *
 * Fonctionnement local, sans API externe.
 * Utilise les données existantes de Django.
 */

const jour = (date) =>
  Date.parse(date + 'T00:00:00Z') / 86400000;

export function analyse(
  c,
  date = new Date().toLocaleDateString('sv-SE', {
    timeZone: 'Africa/Tunis',
  })
) {
  // Dates de la campagne
  const debut = jour(c.date_debut);
  const fin = jour(c.date_fin);
  const aujourdhui = jour(date);

  // Données financières
  const objectif = Number(c.objectif_montant);
  const collecte = Number(c.montant_collecte);

  // Montant restant
  const manque = Math.max(
    0,
    objectif - collecte
  );

  // Durée écoulée et durée restante
  const passe = aujourdhui - debut + 1;
  const reste = fin - aujourdhui;

  // Vérification de l'état de la campagne
  const actif =
    c.statut === 'en_cours' &&
    passe > 0 &&
    reste >= 0 &&
    objectif > 0;

  // Moyenne quotidienne des dons
  const moyenne = actif
    ? collecte / passe
    : 0;

  // Projection du montant final
  const projection = actif
    ? collecte + moyenne * reste
    : null;

  // Calcul du score d'urgence
  const score =
    actif && manque > 0
      ? Math.max(
          1,
          Math.round(
            60 * passe / (passe + reste) +
            40 * manque / objectif
          )
        )
      : 0;

  return {
    actif,
    moyenne,
    projection,
    manque,
    reste,
    score,
    objectif,
    collecte,
  };
}