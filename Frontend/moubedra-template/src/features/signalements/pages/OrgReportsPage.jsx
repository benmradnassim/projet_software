import { useEffect, useMemo, useState } from 'react';
import { Image, Search, RotateCcw } from 'lucide-react';

import { Badge, Button, PageHeader, Panel, SkeletonList, useToast } from '../../../design/components';
import { useApi } from '../../../lib/useApi';
import { listSignalementsOrganisateur, repondreSignalement } from '../api';
import ReportItem from '../components/ReportItem';
import DetailSignalement from '../components/DetailSignalement';
import '../signalements.css';
import { listSignalementsOrganisateur, repondreSignalement, remplacerPhoto } from '../api';
const ITEMS_PER_PAGE = 10;

const TYPES = {
  publication: 'Publication',
  commentaire: 'Commentaire',
  campagne: 'Campagne',
  evenement: 'Événement',
  autre: 'Profil'
};

export default function OrgReportsPage() {
  const toast = useToast();

  const { data, loading } = useApi(listSignalementsOrganisateur, [], []);

  // Filtres
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [type, setType] = useState('all');
  const [sort, setSort] = useState('newest');

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);

  // Réponse à la modération
  const [replyingId, setReplyingId] = useState(null);
  const [replyText, setReplyText] = useState('');
  const [sending, setSending] = useState(false);
  const [replied, setReplied] = useState({});

  const sendReply = async (s) => {
    if (!replyText.trim()) {
      toast('Veuillez saisir une réponse.');
      return;
    }

    try {
      setSending(true);
      await repondreSignalement(s.id, replyText.trim());
      setReplied((r) => ({ ...r, [s.id]: true }));
      setReplyingId(null);
      setReplyText('');
      toast('Réponse envoyée à la modération');
    } catch (err) {
      toast(err?.message || "Erreur lors de l'envoi de la réponse");
    } finally {
      setSending(false);
    }
  };
  const changerPhoto = async (s) => {
  const url = window.prompt('Adresse (URL) de la nouvelle photo :')?.trim();
  if (!url) return;

  try {
    await remplacerPhoto(s.publication, url);
    toast('Photo remplacée');
  } catch (err) {
    toast(err?.message || 'Impossible de remplacer la photo');
  }
};

  // Recherche, filtrage et tri
  const filteredData = useMemo(() => {
    let result = [...(data || [])];

    if (search.trim()) {
      const term = search.toLowerCase().trim();

      result = result.filter((s) =>
        [s.auteur_nom, s.type_label, s.description, s.extrait, s.motif]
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
      return sort === 'newest' ? dateB - dateA : dateA - dateB;
    });

    return result;
  }, [data, search, status, type, sort]);

  useEffect(() => {
    setCurrentPage(1);
  }, [search, status, type, sort]);

  const totalPages = Math.ceil(filteredData.length / ITEMS_PER_PAGE);

  const paginatedData = useMemo(() => {
    const startIndex = (currentPage - 1) * ITEMS_PER_PAGE;
    return filteredData.slice(startIndex, startIndex + ITEMS_PER_PAGE);
  }, [filteredData, currentPage]);

  const resetFilters = () => {
    setSearch('');
    setStatus('all');
    setType('all');
    setSort('newest');
  };

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Communauté', 'Signalements']}
        title="Signalements sur mes contenus"
        subtitle="Répondez avant la décision de la modération."
      />

      <Panel>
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
              <option key={key} value={key}>{label}</option>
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

          <button type="button" className="report-reset" onClick={resetFilters}>
            <RotateCcw size={15} />
            Réinitialiser
          </button>
        </div>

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
                const dejaRepondu = replied[s.id] || !!s.reponse_organisateur;

                return (
                  <ReportItem
                    key={s.id}
                    s={s}
                    signale={false}
                    tone={s.a_traiter ? ['#fde8e4', '#b8371f'] : ['#e5f1e1', '#3d6d31']}
                    aside={
                      <Badge tone={s.a_traiter ? 'wait' : 'ok'}>
                        {s.a_traiter ? 'À traiter' : 'Résolu'}
                      </Badge>
                    }
                  >
                    {s.a_traiter && (
                      <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
                      {s.publication && (
                      <Button variant="navy" size="sm" icon={Image} onClick={() => changerPhoto(s)}>
                      Remplacer la photo
                      </Button>
                    )}

                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={dejaRepondu}
                          onClick={() => setReplyingId(replyingId === s.id ? null : s.id)}
                        >
                          {dejaRepondu ? 'Réponse envoyée' : 'Répondre à la modération'}
                        </Button>

                        {replyingId === s.id && (
                          <div style={{ width: '100%', marginTop: 10 }}>
                            <textarea
                              rows={3}
                              style={{ width: '100%' }}
                              placeholder="Expliquez votre position à la modération..."
                              value={replyText}
                              onChange={(e) => setReplyText(e.target.value)}
                              maxLength={500}
                            />
                            <div className="row" style={{ gap: 8, marginTop: 8 }}>
                              <Button
                                variant="navy"
                                size="sm"
                                disabled={sending}
                                onClick={() => sendReply(s)}
                              >
                                {sending ? 'Envoi...' : 'Envoyer'}
                              </Button>
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => { setReplyingId(null); setReplyText(''); }}
                              >
                                Annuler
                              </Button>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </ReportItem>
                );
              })}
            </ul>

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
        ) : search || status !== 'all' || type !== 'all' ? (
          <p className="muted">Aucun signalement ne correspond à vos critères de recherche.</p>
        ) : (
          <p className="muted">Aucun signalement enregistré sur vos contenus pour le moment.</p>
        )}
      </Panel>
    </div>
  );
}