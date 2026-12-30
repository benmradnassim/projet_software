import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Calendar, CheckCircle, FileText, MapPin, MessageSquare, User, X } from 'lucide-react';
import { Badge, Button } from '../../../design/components';
import BadgeIA from './BadgeIA';

const STATUTS = {
  en_attente: ['wait', 'En attente'],
  en_cours: ['wait', 'En cours d’examen'],
  resolu: ['ok', 'Traité · retiré'],
  rejete: ['grey', 'Classé sans suite'],
};

const date = (d) =>
  d ? new Date(d).toLocaleString('fr-FR', { dateStyle: 'long', timeStyle: 'short' }) : null;

function Info({ icon: Icone, titre, valeur }) {
  if (!valeur) return null;
  return (
    <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
      <span style={{ display: 'grid', placeItems: 'center', width: 34, height: 34,
                     borderRadius: 10, background: '#eef2fb', color: 'var(--navy)',
                     flexShrink: 0 }}>
        <Icone size={17} aria-hidden="true" />
      </span>
      <div>
        <small className="muted">{titre}</small>
        <div style={{ fontWeight: 600 }}>{valeur}</div>
      </div>
    </div>
  );
}

function Bloc({ icon: Icone, titre, fond, bordure, children }) {
  return (
    <section style={{ background: fond, borderLeft: `4px solid ${bordure}`,
                      borderRadius: 10, padding: '12px 14px' }}>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center',
                    fontWeight: 700, color: 'var(--navy)', marginBottom: 6 }}>
        <Icone size={16} aria-hidden="true" />
        {titre}
      </div>
      <div style={{ lineHeight: 1.6, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>
        {children}
      </div>
    </section>
  );
}

export default function DetailSignalement({ s, admin = false }) {
  const [ouvert, setOuvert] = useState(false);
  const [tone, statut] = STATUTS[s.statut] || ['grey', s.statut];

  // Fermer avec la touche Échap
  useEffect(() => {
    if (!ouvert) return undefined;
    const clavier = (e) => e.key === 'Escape' && setOuvert(false);
    window.addEventListener('keydown', clavier);
    return () => window.removeEventListener('keydown', clavier);
  }, [ouvert]);

  return (
    <>
      <Button variant="ghost" size="sm" onClick={() => setOuvert(true)}>
        Détails
      </Button>

      {ouvert && createPortal(
        <div onClick={() => setOuvert(false)}
             style={{ position: 'fixed', inset: 0, zIndex: 1000, padding: 16,
                      background: 'rgba(15,23,42,.55)', backdropFilter: 'blur(3px)',
                      display: 'grid', placeItems: 'center' }}>
          <div role="dialog" aria-modal="true" aria-labelledby={`titre-${s.id}`}
               onClick={(e) => e.stopPropagation()}
               style={{ background: '#fff', borderRadius: 18, width: 'min(560px, 100%)',
                        maxHeight: '88vh', display: 'flex', flexDirection: 'column',
                        overflow: 'hidden', textAlign: 'left',
                        boxShadow: '0 25px 60px rgba(0,0,0,.25)' }}>

            {/* En-tête */}
            <header style={{ background: 'var(--navy)', color: '#fff', padding: '18px 22px',
                             display: 'flex', justifyContent: 'space-between', gap: 12 }}>
              <div>
                <small style={{ opacity: 0.75 }}>{s.type_label || 'Signalement'}</small>
                <h3 id={`titre-${s.id}`} style={{ margin: '2px 0 8px', color: '#fff' }}>
                  Signalement #{s.id}
                </h3>
                <Badge tone={tone}>{statut}</Badge>
              </div>
              <button type="button" onClick={() => setOuvert(false)} aria-label="Fermer"
                      style={{ background: 'rgba(255,255,255,.15)', color: '#fff', border: 0,
                               borderRadius: '50%', width: 34, height: 34, cursor: 'pointer',
                               display: 'grid', placeItems: 'center', flexShrink: 0 }}>
                <X size={18} />
              </button>
            </header>

            {/* Contenu */}
            <div style={{ padding: 22, overflowY: 'auto', display: 'grid', gap: 16 }}>
              <div style={{ display: 'grid', gap: 14,
                            gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))' }}>
                <Info icon={Calendar} titre="Signalé le"
                      valeur={date(s.date_signalement) || s.quand} />
                <Info icon={MapPin} titre="Localisation" valeur={s.localisation} />
                {admin && <Info icon={User} titre="Déclarant" valeur={s.auteur_nom} />}
                <Info icon={CheckCircle} titre="Traité le" valeur={date(s.date_traitement)} />
              </div>

              <Bloc icon={FileText} titre="Description" fond="#f8fafc" bordure="var(--navy)">
                {s.description || s.motif || 'Aucune description.'}
              </Bloc>

              {s.reponse_organisateur && (
                <Bloc icon={MessageSquare} titre="Réponse de l’organisateur"
                      fond="#f1f8ee" bordure="#3d6d31">
                  {s.reponse_organisateur}
                  {s.date_reponse && (
                    <small className="muted" style={{ display: 'block', marginTop: 6 }}>
                      {date(s.date_reponse)}
                    </small>
                  )}
                </Bloc>
              )}

              {admin && s.categorie && (
                <div>
                  <small className="muted">Analyse IA</small>
                  <BadgeIA categorie={s.categorie} aVerifier={s.a_verifier} />
                </div>
              )}
            </div>

            {/* Pied */}
            <footer style={{ padding: '12px 22px', borderTop: '1px solid #e5e7eb',
                             display: 'flex', justifyContent: 'flex-end' }}>
              <Button variant="navy" size="sm" onClick={() => setOuvert(false)}>
                Fermer
              </Button>
            </footer>
          </div>
        </div>,
        document.body
      )}
    </>
  );
}