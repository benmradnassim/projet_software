/**
 * Données fictives — utilisateurs, compte, demandes organisateur.
 * Utilisateur : UtilisateurSerializer (backend/api/serializers/utilisateur.py)
 * Demande : DemandeOrganisateurSerializer
 *   id, utilisateur, motif, date_demande, statut ('en_attente'|'acceptee'|'refusee'), date_traitement, traite_par
 * Champs « UI » : couleur, activite, nom_structure, verifications…
 * Statut d'un compte (migration 0002) : 'actif' | 'suspendu' | 'desactive'.
 */

/** Liste admin. statut : 'actif' | 'suspendu' | 'desactive'. */
export const UTILISATEURS = [
  { id: 1, nom_complet: 'Nour Saada', email: 'nour.saada@example.tn', role: 'citoyen', ville: 'Tunis', date_inscription: '2026-09-12T10:00:00+01:00', statut: 'actif', couleur: '#d9472b', activite: '3 dons · 2 actions' },
  { id: 2, nom_complet: 'Marwa Ltifi', email: 'marwa@mainmain.tn', role: 'organisateur', ville: 'Sfax', date_inscription: '2026-05-03T10:00:00+01:00', statut: 'actif', couleur: '#4f7f42', activite: '4 campagnes' },
  { id: 4, nom_complet: 'Yasmine Ayari', email: 'yasmine.ayari@example.tn', role: 'citoyen', ville: 'Tunis', date_inscription: '2026-06-21T10:00:00+01:00', statut: 'actif', couleur: '#1f3a6b', activite: '1 don · 3 actions' },
  { id: 5, nom_complet: 'Youssef B.', email: 'youssef.b@example.tn', role: 'citoyen', ville: 'Ariana', date_inscription: '2026-10-02T10:00:00+01:00', statut: 'suspendu', couleur: '#c98a3a', activite: '3 signalements reçus' },
  { id: 6, nom_complet: 'Collectif Vert Mahdia', email: 'bonjour@vertmahdia.tn', role: 'organisateur', ville: 'Mahdia', date_inscription: '2026-04-14T10:00:00+01:00', statut: 'actif', couleur: '#2f6f86', activite: '2 campagnes' },
  { id: 7, nom_complet: 'don_rapide_tn', email: 'contact@donrapide.biz', role: 'citoyen', ville: '—', date_inscription: '2026-11-20T10:00:00+01:00', statut: 'desactive', couleur: '#888888', activite: '1 signalement' },
];

export const RESUME_UTILISATEURS = { total: 1284, nouveaux_semaine: 12 };

/** Une vérification de l'analyse IA (voir backend/api/components/demande_organisateur/analyse.py). ok : true | false | null (non vérifiable). */
const v = (cle, libelle, ok, poids, detail = '') => ({ cle, libelle, ok, poids, detail });

/** Demandes organisateur vues par l'admin (GET /api/demandes-organisateur/), avec l'analyse IA. */
export const DEMANDES_ORGANISATEUR = [
  {
    id: 2, nom_structure: 'Club Environnement Bizerte', statut: 'en_attente', statut_label: 'En attente', date_demande: '2026-12-26T10:12:00+01:00', message_admin: '', a_justificatif: true, justificatif_nom: 'recepisse.png', traite_par_nom: null,
    motif: 'Nettoyage des plages et ateliers de recyclage dans 6 écoles de Bizerte depuis 2019, avec 25 bénévoles réguliers. Récépissé de 2021 joint.',
    utilisateur: { id: 17, email: 'hela.bensalem@example.tn', nom_complet: 'Hela Ben Salem', ville: 'Bizerte', date_inscription: '2026-03-02T10:00:00+01:00', totp_actif: true },
    score_ia: 100,
    analyse: {
      score: 100, recommandation: 'valider', similaires: [],
      verifications: [
        v('justificatif', 'Justificatif fourni', true, 15), v('document', 'Document officiel reconnu', true, 10, 'Récépissé de déclaration'),
        v('nom_document', 'Le nom de la structure figure sur le justificatif', true, 20, 'Ressemblance 100 %'), v('presentation', 'Présentation précise', true, 25),
        v('imitation', 'Nom unique (pas d’imitation ni de doublon)', true, 20), v('anciennete', 'Compte créé depuis plus de 7 jours', true, 5, '299 jour(s)'),
        v('connexions', 'Aucune connexion suspecte ces 30 jours', true, 5),
      ],
      presentation: { score: 1, points_forts: ['Actions concrètes décrites', 'Chiffres précis (bénévoles, familles…)', 'Ancienneté indiquée', 'Lieu d’action précisé', 'Présentation détaillée'], manques: [] },
      justificatif: { fourni: true, methode: 'ocr', texte_extrait: 'REPUBLIQUE TUNISIENNE Gouvernorat de Bizerte RECEPISSE DE DECLARATION D’ASSOCIATION Association Club Environnement Bizerte Décret-loi n° 2011-88 du 24/09/2011 Bizerte, le 12/03/2021', elements: { type_document: 'Récépissé de déclaration', parle_association: true, nom_trouve: true, ressemblance_nom: 1, dates: ['24/09/2011', '12/03/2021'] } },
    },
  },
  {
    id: 1, nom_structure: 'Croissant Rouge Tunisienne', statut: 'en_attente', statut_label: 'En attente', date_demande: '2026-12-27T18:40:00+01:00', message_admin: '', a_justificatif: false, justificatif_nom: null, traite_par_nom: null,
    motif: 'Collecte de dons et distribution de colis pour les familles de Tozeur, nous avons besoin de vos dons rapidement.',
    utilisateur: { id: 16, email: 'contact@crt-dons.biz', nom_complet: 'Karim T.', ville: 'Tozeur', date_inscription: '2026-12-25T09:00:00+01:00', totp_actif: false },
    score_ia: 36,
    analyse: {
      score: 36, recommandation: 'prudence',
      similaires: [{ nom: 'Croissant-Rouge Tunisien', type: 'organisation validée', ressemblance: 1, identique: true }],
      verifications: [
        v('justificatif', 'Justificatif fourni', false, 15), v('presentation', 'Présentation précise', true, 25, 'Date de création non indiquée, Présentation courte'),
        v('imitation', 'Nom unique (pas d’imitation ni de doublon)', false, 20, 'Proche de « Croissant-Rouge Tunisien » (organisation validée, 100 %)'),
        v('anciennete', 'Compte créé depuis plus de 7 jours', false, 5, '3 jour(s)'), v('connexions', 'Aucune connexion suspecte ces 30 jours', false, 5, '2 connexion(s) suspecte(s)'),
      ],
      presentation: { score: 0.6, points_forts: ['Actions concrètes décrites', 'Lieu d’action précisé', 'Chiffres précis (bénévoles, familles…)'], manques: ['Date de création non indiquée', 'Présentation courte'] },
      justificatif: { fourni: false, methode: null, texte_extrait: '', elements: null },
    },
  },
  {
    id: 3, nom_structure: '', statut: 'en_attente', statut_label: 'En attente', date_demande: '2026-12-25T08:05:00+01:00', message_admin: '', a_justificatif: false, justificatif_nom: null, traite_par_nom: null,
    motif: 'Je veux aider les gens de mon quartier, c’est important pour moi et pour ma famille.',
    utilisateur: { id: 18, email: 'mehdi.zouari@example.tn', nom_complet: 'Mehdi Zouari', ville: 'Sfax', date_inscription: '2026-09-12T10:00:00+01:00', totp_actif: false },
    score_ia: null,
    analyse: null,
  },
];

/** Tableau de bord citoyen (UI : agrégats). */
export const TABLEAU_DE_BORD = {
  impact: [
    { valeur: '170', libelle: 'TND donnés', compteur: true },
    { valeur: '2', libelle: 'actions bénévoles', compteur: true },
    { valeur: '≈ 3', libelle: 'enfants équipés' },
    { valeur: '6 h', libelle: 'de bénévolat' },
  ],
  nb_causes: 3,
  prochain_rdv: { evenement: 1 },
  activite: [
    { icone: 'check', fond: '#e5f1e1', couleur: '#3d6d31', titre: 'Participation acceptée', info: 'Nettoyons la plage · il y a 20 min', badge: { ton: 'ok', texte: 'Acceptée' } },
    { icone: 'heart', fond: '#ffede7', couleur: '#d9472b', titre: 'Don de 50 TND confirmé', info: 'Un cartable pour chaque rêve · reçu disponible', action: 'recu' },
    { icone: 'clock-3', fond: '#fff3dc', couleur: '#9a6a0b', titre: 'Don D17 en attente', info: 'Un jardin partagé · 20 TND', badge: { ton: 'wait', texte: 'En attente' } },
    { icone: 'message-circle', fond: '#e6edf8', couleur: '#1f3a6b', titre: 'Marwa a répondu à votre commentaire', info: 'Le fil · il y a 3 h' },
  ],
  suivies: [1, 2],
  pour_vous: [3, 5, 7, 6],
};

/** Préférences du compte (UI : pas de champ côté back). */
export const PREFERENCES = {
  notifications: [
    { cle: 'reponses', libelle: 'Réponses à mes demandes', actif: true },
    { cle: 'nouvelles', libelle: 'Nouvelles des campagnes suivies', actif: true },
    { cle: 'urgences', libelle: 'Appels urgents dans ma ville', actif: true },
    { cle: 'lettre', libelle: 'Lettre mensuelle', actif: false },
  ],
  confidentialite: [
    { cle: 'nom_dons', libelle: 'Afficher mon nom sur les dons', actif: false },
    { cle: 'profil_fil', libelle: 'Profil visible dans le fil', actif: true },
  ],
};

/** Journal des connexions (GET /api/utilisateurs/moi/connexions/) : dates relatives à maintenant. */
const ilYa = (heures) => new Date(Date.now() - heures * 3600 * 1000).toISOString();
export const CONNEXIONS = [
  { id: 7, date: ilYa(0.05), ip: '196.203.10.25', appareil: 'Chrome · Windows', methode: 'visage', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.03, suspecte: false, motifs: [] },
  { id: 6, date: ilYa(0.1), ip: '196.203.10.25', appareil: 'Chrome · Windows', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.04, suspecte: false, motifs: [] },
  { id: 5, date: ilYa(26), ip: '41.226.7.80', appareil: 'Firefox · Linux', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.71, suspecte: true, motifs: ['Nouveau réseau', 'Nouvel appareil'] },
  { id: 4, date: ilYa(27), ip: '102.157.3.14', appareil: 'Chrome · Android', resultat: 'echec_mot_de_passe', resultat_label: 'Mot de passe incorrect', score_risque: null, suspecte: false, motifs: [] },
  { id: 3, date: ilYa(50), ip: '196.203.10.25', appareil: 'Chrome · Windows', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.08, suspecte: false, motifs: [] },
  { id: 2, date: ilYa(98), ip: '196.203.10.31', appareil: 'Chrome · Windows', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.11, suspecte: false, motifs: [] },
];

/** Connexions suspectes vues par l'admin (GET /api/utilisateurs/connexions-suspectes/). */
export const CONNEXIONS_SUSPECTES = [
  { ...CONNEXIONS[1], utilisateur: { id: 1, email: 'nour.saada@example.tn', nom_complet: 'Nour Saada', statut: 'actif' } },
  { id: 41, date: ilYa(3), ip: '185.220.101.4', appareil: 'Chrome · Linux', resultat: 'verification', resultat_label: 'Vérification demandée', score_risque: 0.86, suspecte: true, motifs: ['Nouveau réseau', 'Nouvel appareil', 'Plusieurs mots de passe incorrects juste avant'], utilisateur: { id: 7, email: 'contact@donrapide.biz', nom_complet: 'don_rapide_tn', statut: 'actif' } },
  { id: 37, date: ilYa(30), ip: '196.203.10.25', appareil: 'Safari · iPhone', resultat: 'reussie', resultat_label: 'Réussie', score_risque: 0.58, suspecte: true, motifs: ['Comportement inhabituel (modèle IA)'], utilisateur: { id: 4, email: 'yasmine.ayari@example.tn', nom_complet: 'Yasmine Ayari', statut: 'actif' } },
];
