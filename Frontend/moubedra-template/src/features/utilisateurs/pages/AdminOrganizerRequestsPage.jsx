import { useEffect, useRef, useState } from 'react';
import { BadgeCheck, Bot, Check, CircleAlert, CircleCheck, FileSearch, HelpCircle, Mail, RefreshCw, Sparkles, X } from 'lucide-react';
import { Avatar, Badge, Button, EmptyState, Input, PageHeader, Panel, SkeletonList, Tabs, confetti, useToast } from '../../../design/components';
import { formatDate } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { ETATS_DEMANDE, getDemandeOrganisateur, listDemandesOrganisateur, ouvrirJustificatif, relancerAnalyse, traiterDemandeOrganisateur } from '../api';
import '../utilisateurs.css';

const FILTRES = [
  { key: 'actives', label: 'À traiter' },
  { key: 'toutes', label: 'Toutes' },
];
const RECOMMANDATIONS = {
  valider: ['ok', 'Validation recommandée', CircleCheck],
  infos: ['wait', 'Demander des informations', HelpCircle],
  prudence: ['no', 'Prudence : vérifiez avant de valider', CircleAlert],
};
const ATTENTE_MAX = 40; // ~2 min de rafraîchissement pendant que l'analyse tourne

/** Message proposé au demandeur à partir des vérifications qui ont échoué (modifiable par l'admin). */
function messageSuggere(r) {
  const a = r.analyse;
  if (!a?.verifications) return '';
  const ko = Object.fromEntries(a.verifications.filter((v) => v.ok === false).map((v) => [v.cle, v]));
  const demandes = [];
  if (ko.justificatif) demandes.push('joindre votre récépissé de déclaration ou l’extrait du JORT');
  if (ko.nom_document) demandes.push('vérifier que le nom indiqué correspond exactement à celui de votre justificatif');
  if (ko.document) demandes.push('envoyer un document officiel lisible (récépissé, JORT ou statuts)');
  if (ko.presentation) demandes.push(`préciser votre présentation (${a.presentation.manques.join(', ').toLowerCase()})`);
  if (ko.imitation && a.similaires?.[0]) demandes.push(`expliquer votre lien avec « ${a.similaires[0].nom} », dont le nom est très proche du vôtre`);
  if (!demandes.length) return '';
  return `Bonjour, merci pour votre demande. Pour la valider, pourriez-vous ${demandes.join(' ; ')} ?`;
}

function Jauge({ score, ton }) {
  const couleur = { ok: 'var(--green)', wait: '#e8963a', no: 'var(--no-fg)' }[ton] || 'var(--navy)';
  return (
    <div className="ia-jauge" style={{ '--p': score, '--c': couleur }} role="img" aria-label={`Score IA ${score} sur 100`}>
      <b>{score}</b>
      <small>/ 100</small>
    </div>
  );
}

function AnalyseIA({ r, onRelancer, relance }) {
  const a = r.analyse;
  if (!a) {
    return (
      <div className="ia-boite ia-attente" aria-live="polite">
        <Bot size={20} aria-hidden="true" />
        <span>Analyse IA en cours : lecture du justificatif, vérification du nom et de la présentation…</span>
        <Button size="sm" variant="ghost" icon={RefreshCw} loading={relance} loadingText="…" onClick={onRelancer}>
          Lancer l’analyse
        </Button>
      </div>
    );
  }
  if (a.erreur) {
    return (
      <div className="ia-boite ia-attente">
        <CircleAlert size={20} aria-hidden="true" />
        <span>{a.erreur}</span>
        <Button size="sm" variant="ghost" icon={RefreshCw} loading={relance} loadingText="…" onClick={onRelancer}>
          Relancer
        </Button>
      </div>
    );
  }
  const [ton, libelle, IconeReco] = RECOMMANDATIONS[a.recommandation] || RECOMMANDATIONS.infos;
  const elements = a.justificatif?.elements;
  return (
    <div className="ia-boite">
      <div className="ia-tete">
        <Jauge score={a.score} ton={ton} />
        <div className="gw">
          <span className="eyebrow">
            <Sparkles size={14} aria-hidden="true" /> Aide à la décision IA
          </span>
          <Badge tone={ton} icon={IconeReco}>
            {libelle}
          </Badge>
          <small className="muted" style={{ display: 'block', marginTop: 4 }}>
            L’IA ne décide pas : elle vérifie le dossier pour vous.
          </small>
        </div>
        <Button size="sm" variant="ghost" icon={RefreshCw} loading={relance} loadingText="…" onClick={onRelancer} aria-label="Relancer l’analyse IA" />
      </div>

      {a.similaires?.length > 0 && (
        <div className="impact3 warn" style={{ marginTop: 12 }}>
          <CircleAlert size={16} aria-hidden="true" />
          <span>
            Nom {a.similaires[0].identique ? 'identique à' : 'très proche de'} <b>« {a.similaires[0].nom} »</b> ({a.similaires[0].type}, {Math.round(a.similaires[0].ressemblance * 100)} %). Risque
            d’imitation ou de doublon.
          </span>
        </div>
      )}

      <ul className="ia-verifs">
        {a.verifications.map((v) => (
          <li key={v.cle} className="check-row">
            <span className={v.ok === true ? 'okb' : v.ok === false ? 'kob' : 'nab'} aria-hidden="true">
              {v.ok === true ? <Check size={14} /> : v.ok === false ? <X size={14} /> : <HelpCircle size={14} />}
            </span>
            <span>
              {v.libelle}
              <span className="sr-only">{v.ok === true ? ' : oui' : v.ok === false ? ' : non' : ' : non vérifiable'}</span>
              {v.detail && <small className="muted"> · {v.detail}</small>}
            </span>
          </li>
        ))}
      </ul>

      {a.justificatif?.fourni && (
        <details className="ia-ocr">
          <summary>
            <FileSearch size={15} aria-hidden="true" /> Ce que l’IA a lu dans le justificatif
            {a.justificatif.methode && <small className="muted"> ({a.justificatif.methode === 'pdf' ? 'texte du PDF' : 'OCR'})</small>}
          </summary>
          {elements ? (
            <dl>
              <dt>Type</dt>
              <dd>{elements.type_document || 'Non reconnu'}</dd>
              <dt>Nom de la structure</dt>
              <dd>{elements.nom_trouve ? 'Trouvé' : elements.nom_trouve === false ? `Introuvable (ressemblance ${Math.round(elements.ressemblance_nom * 100)} %)` : '—'}</dd>
              <dt>Dates</dt>
              <dd>{elements.dates?.length ? elements.dates.join(', ') : '—'}</dd>
            </dl>
          ) : (
            <p className="muted">Document illisible ou OCR indisponible.</p>
          )}
          {a.justificatif.texte_extrait && <p className="ia-texte">{a.justificatif.texte_extrait}</p>}
        </details>
      )}
    </div>
  );
}

/** Demandes organisateur : liste + dossier + analyse IA ; passe automatiquement au dossier suivant. */
export default function AdminOrganizerRequestsPage() {
  const toast = useToast();
  const [filtre, setFiltre] = useState('actives');
  const { data: list, loading, error, setData } = useApi(listDemandesOrganisateur, [], []);
  const [sel, setSel] = useState(null);
  const [msg, setMsg] = useState('');
  const [msgErr, setMsgErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [relance, setRelance] = useState(false);
  const okRef = useRef(null);

  const visibles = filtre === 'actives' ? list.filter((x) => ['en_attente', 'infos'].includes(x.statut)) : list;
  const r = list.find((x) => x.id === sel);

  useEffect(() => {
    if ((sel === null || !visibles.some((x) => x.id === sel)) && visibles.length) setSel(visibles[0].id);
  }, [visibles, sel]);

  useEffect(() => {
    setMsg('');
    setMsgErr('');
  }, [sel]);

  const remplacer = (d) => setData((l) => l.map((x) => (x.id === d.id ? d : x)));

  // Pendant que l'analyse tourne côté serveur (OCR…), on rafraîchit le dossier toutes les 3 s.
  const enCours = r && !r.analyse && ['en_attente', 'infos'].includes(r.statut);
  useEffect(() => {
    if (!enCours) return undefined;
    let essais = 0;
    const id = setInterval(async () => {
      essais += 1;
      try {
        const d = await getDemandeOrganisateur(r.id);
        if (d?.analyse || essais >= ATTENTE_MAX) {
          if (d) remplacer(d);
          clearInterval(id);
        }
      } catch {
        clearInterval(id);
      }
    }, 3000);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enCours, r?.id]);

  const relancer = async () => {
    setRelance(true);
    try {
      remplacer(await relancerAnalyse(r.id));
    } catch (err) {
      toast(err.message);
    } finally {
      setRelance(false);
    }
  };

  const decide = async (statut) => {
    if (statut !== 'acceptee' && !msg.trim()) {
      setMsgErr('Expliquez votre décision au demandeur (il la recevra par e-mail).');
      return;
    }
    setBusy(true);
    try {
      const { demande } = await traiterDemandeOrganisateur(r.id, statut, msg.trim());
      if (statut === 'acceptee') confetti(okRef.current);
      remplacer({ ...r, ...demande, statut });
      toast(`${ETATS_DEMANDE[statut][1]} · e-mail envoyé à ${r.utilisateur.nom_complet}`);
      const next = list.find((x) => x.id !== r.id && x.statut === 'en_attente');
      if (next) setTimeout(() => setSel(next.id), 700);
    } catch (err) {
      setMsgErr(err.fields?.message || '');
      toast(err.message);
    } finally {
      setBusy(false);
    }
  };

  const suggestion = r ? messageSuggere(r) : '';

  return (
    <div className="pg">
      <PageHeader
        crumbs={['File d’attente', 'Demandes organisateur']}
        title="Demandes organisateur"
        subtitle="Vérifiez chaque structure avant de lui donner le badge. L’IA lit le justificatif et repère les imitations."
        actions={<Tabs variant="boxed" label="Filtrer les demandes" tabs={FILTRES} value={filtre} onChange={setFiltre} />}
      />
      {loading ? (
        <Panel>
          <SkeletonList />
        </Panel>
      ) : error ? (
        <EmptyState title="Impossible de charger les demandes" text={error.message} />
      ) : !visibles.length ? (
        <EmptyState title="Aucune demande" text={filtre === 'actives' ? 'Toutes les demandes ont été traitées.' : 'Les nouvelles demandes apparaîtront ici.'} />
      ) : (
        <div className="g2" style={{ gridTemplateColumns: '1fr 1.3fr' }}>
          <Panel style={{ padding: 8 }}>
            <ul className="list" aria-label="Demandes">
              {visibles.map((x) => {
                const reco = x.analyse?.recommandation && RECOMMANDATIONS[x.analyse.recommandation];
                return (
                  <li key={x.id}>
                    <button type="button" className="it orq" aria-current={x.id === sel} onClick={() => setSel(x.id)}>
                      <Avatar name={x.utilisateur.nom_complet} />
                      <div className="gw">
                        <h4>{x.nom_structure || x.utilisateur.nom_complet}</h4>
                        <small>
                          {x.utilisateur.nom_complet} · {x.utilisateur.ville || '—'} · {formatDate(x.date_demande)}
                        </small>
                      </div>
                      <span style={{ display: 'grid', gap: 4, justifyItems: 'end' }}>
                        <Badge tone={ETATS_DEMANDE[x.statut][0]}>{ETATS_DEMANDE[x.statut][1]}</Badge>
                        {reco ? (
                          <span className={`ia-pastille ${reco[0]}`} title={reco[1]}>
                            <Sparkles size={12} aria-hidden="true" /> {x.score_ia}
                          </span>
                        ) : (
                          x.statut !== 'acceptee' && x.statut !== 'refusee' && <small className="muted">IA…</small>
                        )}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Panel>
          {r && (
            <Panel aria-live="polite">
              <div className="tabc" key={r.id}>
                <div className="row" style={{ gap: 14 }}>
                  <Avatar name={r.utilisateur.nom_complet} size={52} />
                  <div className="gw">
                    <h3 style={{ fontSize: 22 }}>{r.nom_structure || 'Aucune structure indiquée'}</h3>
                    <small className="muted">
                      Demandé par {r.utilisateur.nom_complet} ({r.utilisateur.email}) · {r.utilisateur.ville || '—'} · inscrit le {formatDate(r.utilisateur.date_inscription)}
                    </small>
                  </div>
                  {r.a_justificatif && (
                    <Button size="sm" variant="ghost" icon={FileSearch} onClick={() => ouvrirJustificatif(r.id).catch((err) => toast(err.message))}>
                      Justificatif
                    </Button>
                  )}
                </div>
                <span className="lbl">Présentation</span>
                <p className="motif-box">{r.motif}</p>

                <AnalyseIA r={r} onRelancer={relancer} relance={relance} />

                {['en_attente', 'infos'].includes(r.statut) ? (
                  <>
                    <Input
                      as="textarea"
                      label="Message au demandeur (obligatoire pour refuser ou demander des infos)"
                      style={{ height: 90 }}
                      placeholder="Ex. : merci de joindre votre récépissé…"
                      value={msg}
                      error={msgErr}
                      onChange={(e) => {
                        setMsg(e.target.value);
                        setMsgErr('');
                      }}
                    />
                    {suggestion && !msg && (
                      <button type="button" className="lnk" onClick={() => setMsg(suggestion)} style={{ marginTop: 6 }}>
                        <Sparkles size={14} aria-hidden="true" /> Utiliser le message suggéré à partir de l’analyse
                      </button>
                    )}
                    <div className="row" style={{ marginTop: 14, gap: 10, flexWrap: 'wrap' }}>
                      <Button variant="ghost" icon={X} disabled={busy} onClick={() => decide('refusee')}>
                        Refuser
                      </Button>
                      <Button variant="ghost" icon={Mail} disabled={busy} onClick={() => decide('infos')}>
                        Demander des infos
                      </Button>
                      <Button ref={okRef} icon={BadgeCheck} loading={busy} loadingText="…" style={{ flex: 1, justifyContent: 'center' }} onClick={() => decide('acceptee')}>
                        Valider et donner le badge
                      </Button>
                    </div>
                  </>
                ) : (
                  <p style={{ marginTop: 14 }}>
                    <Badge tone={ETATS_DEMANDE[r.statut][0]}>Décision : {ETATS_DEMANDE[r.statut][1]}</Badge>
                    {r.traite_par_nom && <small className="muted"> · par {r.traite_par_nom}</small>}
                    {r.message_admin && <span className="motif-box" style={{ display: 'block', marginTop: 8 }}>{r.message_admin}</span>}
                  </p>
                )}
              </div>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}
