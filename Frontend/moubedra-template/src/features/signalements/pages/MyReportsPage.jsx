
import { useEffect, useMemo, useState } from 'react';
import { Search, RotateCcw } from 'lucide-react';
import { useApi } from '../../../lib/useApi';
import ReportItem from '../components/ReportItem';
import { listMesSignalements, annulerSignalement } from '../api';
import { Badge, Button, EmptyState, PageHeader, Panel, SkeletonList, useToast } from '../../../design/components';
import '../signalements.css';
import DetailSignalement from '../components/DetailSignalement';
const ITEMS_PER_PAGE = 10;

const STATUTS = {
  en_attente: ['wait', 'En attente'],
  en_cours: ['wait', 'En cours d’examen'],
  resolu: ['ok', 'Traité · retiré'],
  rejete: ['grey', 'Classé sans suite']
};

const TYPES = {
  publication: 'Publication',
  commentaire: 'Commentaire',
  campagne: 'Campagne',
  evenement: 'Événement',
  autre: 'Profil'
};


export default function MyReportsPage() {
  const { data, loading } = useApi(listMesSignalements, [], []);
  const toast = useToast();
  const [annules, setAnnules] = useState({});

  const annuler = async (s) => {
  if (!window.confirm('Annuler ce signalement ?')) return;
  try {
    await annulerSignalement(s.id);
    setAnnules((a) => ({ ...a, [s.id]: true }));
    toast('Signalement annulé');
  } catch (err) {
    toast(err?.message || "Impossible d'annuler");
  }
};

  // Filtres
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [type, setType] = useState('all');
  const [sort, setSort] = useState('newest');

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);

  // Recherche, filtrage et tri
  const filteredData = useMemo(() => {
    let result = (data || []).filter((s) => !annules[s.id]);

    if (search.trim()) {
      const term = search.toLowerCase().trim();

      result = result.filter((s) =>
        [
          s.type_label,
          s.description,
          s.extrait,
          s.motif,
          s.resultat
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

    result.sort((a, b) => {
      const dateA = new Date(a.date_signalement || 0).getTime();
      const dateB = new Date(b.date_signalement || 0).getTime();

      return sort === 'newest'
        ? dateB - dateA
        : dateA - dateB;
    });

    return result;
  }, [data, search, status, type, sort]);

  // Revenir à la première page lorsque les filtres changent
  useEffect(() => {
    setCurrentPage(1);
  }, [search, status, type, sort]);

  // Calcul de la pagination
  const totalPages = Math.ceil(filteredData.length / ITEMS_PER_PAGE);
  useEffect(() => {
  if (totalPages && currentPage > totalPages) setCurrentPage(totalPages);
}, [currentPage, totalPages]);

  const paginatedData = useMemo(() => {
    const startIndex = (currentPage - 1) * ITEMS_PER_PAGE;
    return filteredData.slice(startIndex, startIndex + ITEMS_PER_PAGE);
  }, [filteredData, currentPage]);

  // Réinitialisation
  const resetFilters = () => {
    setSearch('');
    setStatus('all');
    setType('all');
    setSort('newest');
  };

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Communauté', 'Mes signalements']}
        title="Mes signalements"
        subtitle="Suivez ce que vous avez signalé à l’équipe de modération."
      />

      <Panel>
        {/* Recherche et filtres */}
        <div className="report-filters">
          <div className="report-search">
            <Search size={17} />
            <input
              type="search"
              placeholder="Rechercher un signalement..."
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
            value={sort}
            onChange={(e) => setSort(e.target.value)}
            aria-label="Trier par date"
          >
            <option value="newest">Plus récents</option>
            <option value="oldest">Plus anciens</option>
          </select>

          <button
            type="button"
            className="report-reset"
            onClick={resetFilters}
          >
            <RotateCcw size={15} />
            Réinitialiser
          </button>
        </div>

        {/* Nombre de résultats */}
        {!loading && (
          <p className="muted" style={{ margin: '12px 0' }}>
            {filteredData.length} signalement(s) trouvé(s)
          </p>
        )}

        {loading ? (
          <SkeletonList />
        ) : filteredData.length ? (
          <>
            <ul className="list">
              {paginatedData.map((s) => {
                const [tone, label] = STATUTS[s.statut] || ['grey', 'Inconnu'];
                return (
                  
                  <ReportItem
                    key={s.id}
                    s={s}
                    aside={
                      <div style={{ textAlign: 'right' }}>
                        <Badge tone={tone}>
                          {s.resultat || label}
                        </Badge>
                        <small style={{ display: 'block', marginTop: 6 }}>
                          {s.quand}
                        </small>
                      </div>
                    }
                  >
                 <div className="row" style={{ gap: 8, marginTop: 10 }}>
                 {s.statut === 'en_attente' && (
                <Button variant="ghost" size="sm" onClick={() => annuler(s)}>
                Annuler mon signalement
                </Button>
                  )}
                 <DetailSignalement s={s} />
                </div>
               </ReportItem>
                );
              })}
            </ul>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="report-pagination">
                <button
                  type="button"
                  className="report-page-button"
                  disabled={currentPage === 1}
                  onClick={() => setCurrentPage((page) => page - 1)}
                >
                  Précédent
                </button>

                {Array.from({ length: totalPages }, (_, index) => index + 1).map((page) => (
                  <button
                    type="button"
                    key={page}
                    className={`report-page-button ${currentPage === page ? 'active' : ''}`}
                    onClick={() => setCurrentPage(page)}
                  >
                    {page}
                  </button>
                ))}

                <button
                  type="button"
                  className="report-page-button"
                  disabled={currentPage === totalPages}
                  onClick={() => setCurrentPage((page) => page + 1)}
                >
                  Suivant
                </button>
              </div>
            )}
          </>
        ) : (
          search || status !== 'all' || type !== 'all' ? (
            <EmptyState
              image="fil"
              title="Aucun résultat"
              text="Aucun signalement ne correspond à vos critères de recherche."
            />
          ) : (
            <EmptyState
              image="fil"
              title="Aucun signalement"
              text="Utilisez le menu ⋯ d’une publication pour signaler un contenu."
            />
          )
        )}
      </Panel>
    </div>
  );
}
