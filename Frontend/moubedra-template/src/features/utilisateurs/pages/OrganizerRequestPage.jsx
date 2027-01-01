import { useRef, useState } from 'react';
import { BadgeCheck, CircleAlert, FileText, Hourglass, Megaphone, Paperclip, Send, Users, Wallet, X } from 'lucide-react';
import { Badge, Button, Input, PageHeader, Panel, SkeletonList, Textarea, useToast } from '../../../design/components';
import { formatDate } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { ETATS_DEMANDE, JUSTIFICATIF_ACCEPT, JUSTIFICATIF_MAX_MO, annulerDemande, completerDemande, demanderOrganisateur, getMaDemande } from '../api';
import '../utilisateurs.css';

const ETAPES = [
  ['Vous envoyez la demande', '2 minutes'],
  ['L’équipe vérifie', 'Sous 48 h, par e-mail'],
  ['Badge « vérifié » activé', 'Votre profil devient organisateur'],
  ['Première campagne en ligne', 'Avec nos conseils'],
];

/** Champ fichier du justificatif : clic ou glisser-déposer, vérifie le format et la taille avant l'envoi. */
function ChampJustificatif({ fichier, nomActuel, onChange, error }) {
  const ref = useRef(null);
  const [survol, setSurvol] = useState(false);
  const choisir = (f) => {
    if (!f) return;
    const ext = `.${f.name.split('.').pop().toLowerCase()}`;
    if (!JUSTIFICATIF_ACCEPT.split(',').includes(ext)) return onChange(null, 'Formats acceptés : PDF, PNG, JPG ou WEBP.');
    if (f.size > JUSTIFICATIF_MAX_MO * 1024 * 1024) return onChange(null, `Fichier trop lourd : ${JUSTIFICATIF_MAX_MO} Mo maximum.`);
    onChange(f, '');
  };
  return (
    <>
      <span className="lbl">Justificatif (facultatif, mais il accélère la validation)</span>
      <input ref={ref} type="file" accept={JUSTIFICATIF_ACCEPT} hidden onChange={(e) => choisir(e.target.files?.[0])} />
      <button
        type="button"
        className={`droparea${survol ? ' on' : ''}`}
        onClick={() => ref.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setSurvol(true);
        }}
        onDragLeave={() => setSurvol(false)}
        onDrop={(e) => {
          e.preventDefault();
          setSurvol(false);
          choisir(e.dataTransfer.files?.[0]);
        }}
      >
        {fichier || nomActuel ? <Paperclip size={22} aria-hidden="true" /> : <FileText size={22} aria-hidden="true" />}
        <br />
        {fichier ? fichier.name : nomActuel ? `${nomActuel} (cliquez pour le remplacer)` : 'Glissez le récépissé ou le JORT (PDF, image · 5 Mo max)'}
      </button>
      {fichier && (
        <button type="button" className="lnk" onClick={() => onChange(null, '')} style={{ marginTop: 6 }}>
          <X size={14} aria-hidden="true" /> Retirer le fichier
        </button>
      )}
      {error && (
        <small className="cap4" role="alert">
          {error}
        </small>
      )}
      <small className="muted" style={{ display: 'block', marginTop: 6 }}>
        Le document est lu automatiquement pour vérifier le nom de votre structure. Il reste privé : seuls vous et l’équipe moubedra y avez accès.
      </small>
    </>
  );
}

export default function OrganizerRequestPage() {
  const toast = useToast();
  const { data: demande, loading, setData } = useApi(getMaDemande, []);
  const [nom, setNom] = useState(null); // null : pas encore modifié (pré-rempli depuis la demande)
  const [motif, setMotif] = useState(null);
  const [fichier, setFichier] = useState(null);
  const [errs, setErrs] = useState({});
  const [sending, setSending] = useState(false);

  const active = demande && ['en_attente', 'infos'].includes(demande.statut);
  const aCompleter = demande?.statut === 'infos';
  const nomVal = nom ?? (aCompleter ? demande.nom_structure : '');
  const motifVal = motif ?? (aCompleter ? demande.motif : '');

  const send = async () => {
    const e = {};
    if (!nomVal.trim()) e.nom = 'Entrez le nom de votre structure.';
    if (motifVal.trim().length < 40) e.motif = 'Présentez votre structure en 40 caractères minimum.';
    setErrs(e);
    if (Object.keys(e).length) {
      toast('Complétez le nom et la présentation (40 caractères min.)');
      document.getElementById(e.nom ? 'o-nom' : 'o-motif')?.focus();
      return;
    }
    setSending(true);
    try {
      const payload = { nom_structure: nomVal.trim(), motif: motifVal.trim(), justificatif: fichier };
      setData(aCompleter ? await completerDemande(demande.id, payload) : await demanderOrganisateur(payload));
      setFichier(null);
      setNom(null);
      setMotif(null);
    } catch (err) {
      const f = err.fields || {};
      setErrs({ nom: f.nom_structure, motif: f.motif, justificatif: f.justificatif });
      toast(err.message);
    } finally {
      setSending(false);
    }
  };

  const annuler = async () => {
    try {
      await annulerDemande(demande.id);
      setData(null);
      toast('Demande annulée');
    } catch (err) {
      toast(err.message);
    }
  };

  const enAttente = demande?.statut === 'en_attente';

  return (
    <div className="pg">
      <PageHeader crumbs={['Compte', 'Devenir organisateur']} title="Lancez vos propres actions" subtitle="Associations et collectifs : collectez des dons et mobilisez des bénévoles." />
      <div className="dg">
        <Panel>
          {loading ? (
            <SkeletonList />
          ) : enAttente ? (
            <div className="okbox tabc" aria-live="polite">
              <div className="okc" style={{ background: '#e8963a' }} aria-hidden="true">
                <Hourglass size={42} />
              </div>
              <h2 style={{ fontSize: 26 }}>Demande envoyée</h2>
              <p style={{ color: 'var(--muted)', marginTop: 6 }}>
                {demande.nom_structure} · déposée le {formatDate(demande.date_demande)} · examen sous 48 h.
                {demande.justificatif_nom ? ` Justificatif : ${demande.justificatif_nom}.` : ' Sans justificatif : l’équipe pourra vous en demander un.'}
              </p>
              <div className="row" style={{ gap: 10, justifyContent: 'center', marginTop: 16, flexWrap: 'wrap' }}>
                <Button icon={Megaphone} onClick={() => toast('Le brouillon sera disponible après validation du badge')}>
                  Préparer un brouillon
                </Button>
                <Button variant="ghost" onClick={annuler}>
                  Annuler ma demande
                </Button>
              </div>
            </div>
          ) : demande?.statut === 'acceptee' ? (
            <div className="okbox tabc">
              <div className="okc" aria-hidden="true">
                <BadgeCheck size={42} />
              </div>
              <h2 style={{ fontSize: 26 }}>Vous êtes organisateur vérifié</h2>
              <p style={{ color: 'var(--muted)', marginTop: 6 }}>Reconnectez-vous pour accéder à votre espace organisateur.</p>
            </div>
          ) : (
            <>
              {aCompleter && (
                <div className="impact3 warn" style={{ marginBottom: 14 }} role="status">
                  <CircleAlert size={16} aria-hidden="true" />
                  <span>
                    <b>L’équipe a besoin de précisions :</b> {demande.message_admin}
                  </span>
                </div>
              )}
              {demande?.statut === 'refusee' && (
                <div className="impact3 warn" style={{ marginBottom: 14 }} role="status">
                  <CircleAlert size={16} aria-hidden="true" />
                  <span>
                    Votre demande précédente n’a pas été validée{demande.message_admin ? ` : ${demande.message_admin}` : '.'} Vous pouvez en déposer une nouvelle.
                  </span>
                </div>
              )}
              <div className="row" style={{ gap: 12, marginBottom: 6, flexWrap: 'wrap' }}>
                {[
                  [BadgeCheck, 'Badge vérifié'],
                  [Wallet, 'Collecte en ligne'],
                  [Users, 'Bénévoles + QR code'],
                ].map(([IconCmp, l]) => (
                  <div className="perkbox" key={l}>
                    <IconCmp size={18} aria-hidden="true" />
                    {l}
                  </div>
                ))}
              </div>
              <Input id="o-nom" label="Nom de l’association ou du collectif" placeholder="Ex. : Main dans la Main" value={nomVal} onChange={(e) => setNom(e.target.value)} error={errs.nom} />
              <Textarea
                id="o-motif"
                label="Présentez votre structure et vos actions"
                placeholder="Depuis quand existez-vous, où agissez-vous, combien de bénévoles…"
                maxLength={2000}
                value={motifVal}
                onChange={(e) => setMotif(e.target.value)}
                error={errs.motif}
                hint={`${motifVal.length} / 2000 · 40 caractères minimum`}
              />
              <ChampJustificatif
                fichier={fichier}
                nomActuel={aCompleter ? demande.justificatif_nom : null}
                error={errs.justificatif}
                onChange={(f, erreur) => {
                  setFichier(f);
                  setErrs((x) => ({ ...x, justificatif: erreur }));
                }}
              />
              <Button size="wide" icon={Send} style={{ marginTop: 18, height: 52 }} loading={sending} loadingText="Envoi…" onClick={send}>
                {aCompleter ? 'Envoyer les compléments' : 'Envoyer ma demande'}
              </Button>
              {aCompleter && (
                <p className="switch">
                  <button type="button" className="lnk" onClick={annuler}>
                    Annuler ma demande
                  </button>
                </p>
              )}
            </>
          )}
        </Panel>
        <aside className="sticky2">
          <Panel title="Comment ça se passe ?">
            <ol className="tl2">
              {ETAPES.map(([t, d], i) => {
                const etape = demande?.statut === 'acceptee' ? 3 : active ? 1 : 0;
                return (
                  <li key={t} className={i <= etape ? undefined : 'fut'}>
                    <b>
                      {t}
                      {active && i === 1 && (
                        <>
                          {' '}
                          <Badge tone={ETATS_DEMANDE[demande.statut][0]}>{aCompleter ? 'infos demandées' : 'en cours'}</Badge>
                        </>
                      )}
                    </b>
                    <small>{d}</small>
                  </li>
                );
              })}
            </ol>
          </Panel>
        </aside>
      </div>
    </div>
  );
}
