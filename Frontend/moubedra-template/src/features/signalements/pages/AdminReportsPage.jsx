
import { useEffect, useMemo, useState } from 'react';
import { ShieldCheck, Search, RotateCcw, Download } from 'lucide-react';
import BadgeIA from '../components/BadgeIA';
import Similaires from '../components/Similaires';
import DetailSignalement from '../components/DetailSignalement';
import Statistiques from '../components/Statistiques';

import {
  Badge,
  Button,
  DataTable,
  PageHeader,
  Panel,
  SkeletonList,
  useToast
} from '../../../design/components';
import { useApi } from '../../../lib/useApi';
import {
  getRegle42,
  listSignalementsAdmin,
  traiterSignalement
} from '../api';
import '../signalements.css';

const REGLE = getRegle42();
const ITEMS_PER_PAGE = 10;

const TYPES = {
  publication: 'Publication',
  commentaire: 'Commentaire',
  campagne: 'Campagne',
  evenement: 'Événement',
  autre: 'Profil'
};

const STATUTS = {
  en_attente: 'En attente',
  en_cours: 'En cours',
  resolu: 'Traité',
  rejete: 'Classé sans suite'
};
const CATEGORIES = {
  autre: 'Autre',
  insultes: 'Insultes',
  expressions_vulgaires: 'Expressions vulgaires',
  harcelement: 'Harcèlement',
  menaces: 'Menaces',
  discrimination: 'Discrimination',
  discours_haineux: 'Discours haineux',
  non_analyse: 'Non analysé'
};
/** File des signalements (priorité, nombre de personnes) + rappel de la règle 4.2. */
export default function AdminReportsPage() {
  const toast = useToast();
  const { data, loading } = useApi(listSignalementsAdmin, [], []);
  const [done, setDone] = useState({});

  // Recherche et filtres
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [type, setType] = useState('all');
  const [category, setCategory] = useState('all');
  const [sort, setSort] = useState('newest');

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);

  // Recherche, filtrage et tri
  const filteredData = useMemo(() => {
    let result = [...(data || [])];

    if (search.trim()) {
      const term = search.toLowerCase().trim();

      result = result.filter((s) =>
        [
          s.auteur_nom,
          s.description,
          s.extrait,
          s.type_label,
          s.motif,
        ]
          .join(' ')
          .toLowerCase()
          .includes(term)
      );
    }

    if (status !== 'all') {
      result = result.filter((s) => s.statut === status);
    }

    if (type !== 'all') {
      result = result.filter((s) => s.type === type);
    }
    if (category !== 'all') {
  result = result.filter((s) => (s.categorie || 'non_analyse') === category);
}

result.sort((a, b) => {
  const prio = (b.priorite === 'haute') - (a.priorite === 'haute');
  if (prio) return prio;
  const dateA = new Date(a.date_signalement || 0).getTime();
  const dateB = new Date(b.date_signalement || 0).getTime();
  return sort === 'newest' ? dateB - dateA : dateA - dateB;
});

    return result;
}, [data, search, status, type, category, sort]);

  // Revenir à la première page lorsque les filtres changent
  useEffect(() => {
    setCurrentPage(1);
}, [search, status, type, category, sort]);

  // Calcul des pages
  const totalPages = Math.ceil(filteredData.length / ITEMS_PER_PAGE);

  const paginatedData = useMemo(() => {
    const startIndex = (currentPage - 1) * ITEMS_PER_PAGE;
    return filteredData.slice(startIndex, startIndex + ITEMS_PER_PAGE);
  }, [filteredData, currentPage]);

  // Réinitialiser les filtres
  const resetFilters = () => {
    setSearch('');
    setStatus('all');
    setType('all');
    setSort('newest');
    setCategory('all');
  };

  // Exporter tous les résultats filtrés au format CSV
  const exportCSV = () => {
    if (filteredData.length === 0) {
      toast('Aucun signalement à exporter.');
      return;
    }

    const headers = [
      'ID',
      'Type',
      'Description',
      'Motif',
      'Auteur',
      'Statut',
      'Priorité',
      'Nombre de signalants',
      'Date du signalement'
    ];

    // Échapper les valeurs pour garantir un CSV valide
    const csvCell = (value) => {
      let text = String(value ?? '');

      // Éviter l'exécution de formules lors de l'ouverture dans Excel
      if (/^[\s]*[=+\-@]/.test(text)) {
        text = `'${text}`;
      }

      return `"${text.replace(/"/g, '""')}"`;
    };

    const rows = filteredData.map((s) => {
      const date = s.date_signalement
        ? new Date(s.date_signalement).toLocaleString('fr-FR')
        : '';

      return [
        s.id,
        s.type_label || TYPES[s.type] || s.type,
        s.description || s.extrait,
        s.motif,
        s.auteur_nom,
        STATUTS[s.statut] || s.statut,
        s.priorite,
        s.nb_signalants ?? 1,
        date
      ];
    });

    const csvContent = [
      headers.map(csvCell).join(';'),
      ...rows.map((row) => row.map(csvCell).join(';'))
    ].join('\n');

    // BOM UTF-8 pour préserver les accents dans Excel
    const blob = new Blob(
      ['\uFEFF' + csvContent],
      { type: 'text/csv;charset=utf-8;' }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');

    const today = new Date().toISOString().slice(0, 10);

    link.href = url;
    link.download = `signalements_${today}.csv`;

    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    URL.revokeObjectURL(url);

    toast(`${filteredData.length} signalement(s) exporté(s).`);
  };

  const act = async (s, decision) => {
    if (decision === 'retirer' && !window.confirm('Retirer ce contenu ?')) return;
    try {
      await traiterSignalement(s.id, decision);
      const label = decision === 'retirer'
        ? 'Retiré · auteur averti'
        : 'Classé sans suite';

      setDone((d) => ({ ...d, [s.id]: label }));
      toast(label);
    } catch (err) {
      toast(err?.message || 'Erreur lors du traitement du signalement');
    }
  };

  return (
    <div className="pg">
      <PageHeader
        crumbs={['File d’attente', 'Signalements']}
        title="Signalements"
        subtitle="Triés par priorité et par nombre de personnes qui signalent."
      />
      <Statistiques refresh={Object.keys(done).length} />

      <Panel>
        {/* FILTRES */}
        <div className="report-filters">
          <div className="report-search">
            <Search size={17} />
            <input
              type="search"
              placeholder="Rechercher un auteur, un contenu..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            aria-label="Filtrer par statut"
          >
            <option value="all">Tous les statuts</option>
            <option value="en_attente">En attente</option>
            <option value="en_cours">En cours</option>
            <option value="resolu">Traités</option>
            <option value="rejete">Classés sans suite</option>
          </select>

          <select
            value={type}
            onChange={(e) => setType(e.target.value)}
            aria-label="Filtrer par type"
          >
            <option value="all">Tous les types</option>
            {Object.entries(TYPES).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <select
  value={category}
  onChange={(e) => setCategory(e.target.value)}
  aria-label="Filtrer par catégorie IA"
>
  <option value="all">Toutes les catégories</option>
  {Object.entries(CATEGORIES).map(([key, label]) => (
    <option key={key} value={key}>
      {label}
    </option>
  ))}
</select>

          <select
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            aria-label="Trier par date"
          >
            <option value="newest">Plus récents</option>
            <option value="oldest">Plus anciens</option>
          </select>

          <Button
            variant="ghost"
            size="sm"
            icon={RotateCcw}
            onClick={resetFilters}
          >
            Réinitialiser
          </Button>

          <Button
            variant="navy"
            size="sm"
            icon={Download}
            onClick={exportCSV}
            disabled={loading || filteredData.length === 0}
          >
            Exporter CSV
          </Button>
        </div>

        {/* COMPTEUR */}
        <p className="muted" style={{ margin: '12px 0' }}>
          {filteredData.length} signalement(s) trouvé(s)
        </p>

        {loading ? (
          <SkeletonList />
        ) : (
          <DataTable
            caption="Signalements à traiter"
            rows={paginatedData}
            rowClassName={(s) => (done[s.id] ? 'done-row' : undefined)}
            columns={[
              {
                key: 'contenu',
                header: 'Contenu',
                render: (s) => (
                  <>
                    <b style={{ color: 'var(--navy)' }}>
                      {s.type_label || TYPES[s.type]}
                    </b>
                    <br />
                    <small className="muted">{s.extrait}</small>
                  </>
                ),
              },
              {
                key: 'motif',
                header: 'Motif',
                render: (s) => (
                  <>
                    {s.motif}{' '}
                    {s.regle && (
                      <Badge tone="info" title="Règle de la communauté">
                        Règle {s.regle}
                      </Badge>
                    )}
                  </>
                ),
              },
              {
                key: 'nb',
                header: 'Signalé par',
                render: (s) =>
                  `${s.nb_signalants} personne${s.nb_signalants > 1 ? 's' : ''}`
              },
              {
                key: 'prio',
                header: 'Priorité',
                render: (s) => (
                  <Badge tone={s.priorite === 'haute' ? 'no' : 'wait'}>
                    {s.priorite}
                  </Badge>
                )
              },
              {
                key: 'auteur',
                header: 'Auteur',
                render: (s) => s.auteur_nom
              },
              { key: 'detail', header: 'Détails',
              render: (s) => <DetailSignalement key={s.id} s={s} admin /> },
              {
              key: 'similaires',
              header: 'Similaires',
              render: (s) => <Similaires key={s.id} id={s.id} />,
              },
              {
                key: 'action',
                header: 'Action',
                align: 'right',
render: (s) => {
  const traite = done[s.id] || ['resolu', 'rejete'].includes(s.statut);
  if (traite) {
    const retire = done[s.id]?.startsWith('Retiré') || s.statut === 'resolu';
    return (
      <Badge tone={retire ? 'ok' : 'grey'}>
        {done[s.id] || STATUTS[s.statut]}
      </Badge>
    );
  }
  return (
    <div className="row" style={{ gap: 6, justifyContent: 'flex-end' }}>
      <Button variant="ghost" size="sm" onClick={() => act(s, 'classer')}>Classer</Button>
      <Button variant="navy" size="sm" onClick={() => act(s, 'retirer')}>Retirer</Button>
    </div>
  );
},
},
              {
                key: 'ia',
               header: 'Analyse IA',
               render: (s) =>
               s.categorie
               ? <BadgeIA categorie={s.categorie} aVerifier={s.a_verifier} />
              : <span className="muted">Non analysé</span>,
              },
            ]}
          />
        )}

        {!loading && filteredData.length === 0 && (
          <p className="muted">
            Aucun signalement ne correspond à votre recherche.
          </p>
        )}

        {/* PAGINATION */}
        {!loading && totalPages > 1 && (
          <div className="report-pagination">
            <button
              className="report-page-button"
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((page) => page - 1)}
            >
              Précédent
            </button>

            {Array.from({ length: totalPages }, (_, index) => index + 1).map((page) => (
              <button
                key={page}
                className={`report-page-button ${currentPage === page ? 'active' : ''}`}
                onClick={() => setCurrentPage(page)}
              >
                {page}
              </button>
            ))}

            <button
              className="report-page-button"
              disabled={currentPage === totalPages}
              onClick={() => setCurrentPage((page) => page + 1)}
            >
              Suivant
            </button>
          </div>
        )}
      </Panel>

      <Panel
        style={{
          marginTop: 16,
          background: 'var(--mint-l)',
          border: 0
        }}
        aria-labelledby="regle42"
      >
        <h3
          id="regle42"
          style={{
            fontSize: 20,
            display: 'flex',
            gap: 8,
            alignItems: 'center',
            marginBottom: 8
          }}
        >
          <ShieldCheck size={18} aria-hidden="true" />
          {REGLE.titre}
        </h3>
        <p style={{ color: '#2f5426', fontSize: 15 }}>
          {REGLE.texte}
        </p>
      </Panel>
    </div>
  );
}
