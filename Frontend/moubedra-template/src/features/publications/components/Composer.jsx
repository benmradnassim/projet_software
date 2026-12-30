import { useEffect, useRef, useState } from 'react';
import { Image, Lock, Megaphone, Plus, Send, ShieldAlert, ShieldCheck, ShieldX, X } from 'lucide-react';
import { useAuth } from '../../../app/AuthContext';
import { Avatar, Button, Icon, Select, useToast } from '../../../design/components';
import { creerPublication, getTypesComposer, verifierTexte } from '../api';
import CampaignPicker from './CampaignPicker';

const TYPES = getTypesComposer();
const MAX = 500;
const MAX_QUESTION = 200; // une question est enregistrée dans le titre
const MAX_REPONSES = 4;
const PHOTO_MAX = 5 * 1024 * 1024;
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

/**
 * Zone de publication : choix du type (types organisateur verrouillés pour les citoyens),
 * photo, campagne liée, réponses d'une question, vérification IA, envoi.
 */
export default function Composer({ onPublished }) {
  const { user, role } = useAuth();
  const toast = useToast();
  const [type, setType] = useState('thanks');
  const [text, setText] = useState('');
  const [ai, setAi] = useState(null); // null | 'checking' | { verdict: 'ok' | 'revue' | 'bloque', motif }
  const [erreur, setErreur] = useState('');
  const [state, setState] = useState('idle'); // idle | sending | done
  const [photo, setPhoto] = useState(null); // { file, url }
  const [campagne, setCampagne] = useState(null);
  const [choixCampagne, setChoixCampagne] = useState(false);
  const [reponses, setReponses] = useState(['', '']);
  const [duree, setDuree] = useState(7);
  const fileRef = useRef(null);
  const max = type === 'poll' ? MAX_QUESTION : MAX;
  const taRef = useRef(null);
  const aiTimer = useRef();
  const aiAbort = useRef();
  const canOrganize = role === 'organisateur' || role === 'admin';
  const current = TYPES.find((t) => t.type === type);

  useEffect(
    () => () => {
      clearTimeout(aiTimer.current);
      aiAbort.current?.abort();
    },
    [],
  );

  // libère l'aperçu quand la photo change
  useEffect(() => () => photo && URL.revokeObjectURL(photo.url), [photo]);

  const choisirPhoto = (e) => {
    const file = e.target.files[0];
    e.target.value = ''; // permet de rechoisir le même fichier
    if (!file) return;
    if (!PHOTO_TYPES.includes(file.type)) setErreur('Formats acceptés : JPG, PNG ou WebP.');
    else if (file.size > PHOTO_MAX) setErreur('La photo ne doit pas dépasser 5 Mo.');
    else {
      setErreur('');
      setPhoto({ file, url: URL.createObjectURL(file) });
    }
  };

  // US 7.6 : vérification IA côté serveur, 600 ms après la dernière frappe
  const onChange = (e) => {
    const v = e.target.value.slice(0, max);
    setText(v);
    setErreur('');
    clearTimeout(aiTimer.current);
    aiAbort.current?.abort();
    if (!v.trim()) {
      setAi(null);
      return;
    }
    setAi('checking');
    aiTimer.current = setTimeout(() => {
      const ctrl = new AbortController();
      aiAbort.current = ctrl;
      verifierTexte(v, { signal: ctrl.signal })
        .then(setAi)
        .catch((err) => err?.name !== 'AbortError' && setAi(null));
    }, 600);
  };

  const pick = (t) => {
    if (t.organisateur && !canOrganize) {
      toast('Devenez organisateur vérifié pour publier ce type');
      return;
    }
    setType(t.type);
    taRef.current?.focus();
  };

  const publish = async () => {
    if (state !== 'idle') return;
    const contenu = text.trim();
    if (!contenu) {
      setErreur('Écrivez un message avant de publier.');
      taRef.current?.focus();
      return;
    }
    const options = reponses.map((r) => r.trim()).filter(Boolean);
    if (type === 'poll') {
      const probleme =
        contenu.length > MAX_QUESTION
          ? `Une question ne peut pas dépasser ${MAX_QUESTION} caractères.`
          : options.length < 2
            ? 'Proposez au moins deux réponses.'
            : new Set(options.map((o) => o.toLowerCase())).size !== options.length
              ? 'Chaque réponse doit être différente.'
              : '';
      if (probleme) {
        setErreur(probleme);
        return;
      }
    }
    setState('sending');
    setErreur('');
    try {
      const p = await creerPublication({
        type,
        contenu,
        photo: photo?.file,
        campagne,
        options,
        duree,
        auteur: { ...user, initiales: user.nom_complet.split(' ').map((w) => w[0]).join('').slice(0, 2) },
      });
      if (p.statut === 'en_attente') {
        toast('Merci ! Votre publication sera visible après vérification par la modération.');
      } else {
        onPublished?.(p);
      }
      setText('');
      setPhoto(null);
      setCampagne(null);
      setReponses(['', '']);
      setDuree(7);
      setAi(null);
      setState('done');
      setTimeout(() => setState('idle'), 1400);
    } catch (err) {
      setErreur(err?.fields?.contenu || err?.message || 'Publication impossible pour le moment.');
      setState('idle');
    }
  };

  return (
    <div className="panel comp">
      <div className="row1">
        <Avatar name={user.nom_complet} color={user.couleur} />
        <div style={{ flex: 1 }}>
          <label htmlFor="composer" className="sr-only">
            Votre publication
          </label>
          <textarea
            id="composer"
            ref={taRef}
            value={text}
            onChange={onChange}
            placeholder={current.placeholder}
            maxLength={max}
            aria-invalid={!!erreur || undefined}
            aria-describedby={erreur ? 'composer-err' : undefined}
          />
          {erreur && (
            <small className="field-err" id="composer-err" role="alert">
              {erreur}
            </small>
          )}
        </div>
      </div>
      {photo && (
        <div className="comp-photo">
          <img src={photo.url} alt="Aperçu de votre photo" />
          <button type="button" onClick={() => setPhoto(null)} aria-label="Retirer la photo">
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      )}
      {campagne && (
        <span className="linkcamp comp-camp">
          <Megaphone size={14} aria-hidden="true" /> {campagne.titre}
          <button type="button" onClick={() => setCampagne(null)} aria-label="Retirer la campagne liée">
            <X size={14} aria-hidden="true" />
          </button>
        </span>
      )}
      {type === 'poll' && (
        <fieldset className="comp-poll">
          <legend className="lbl">Réponses proposées</legend>
          {reponses.map((r, i) => (
            <div className="rep" key={i}>
              <input
                className="inp3"
                aria-label={`Réponse ${i + 1}`}
                placeholder={`Réponse ${i + 1}`}
                maxLength={80}
                value={r}
                onChange={(e) => {
                  const v = e.target.value;
                  setErreur('');
                  setReponses((l) => l.map((x, j) => (j === i ? v : x)));
                }}
              />
              {reponses.length > 2 && (
                <button type="button" className="tool" aria-label={`Retirer la réponse ${i + 1}`} onClick={() => setReponses((l) => l.filter((_, j) => j !== i))}>
                  <X size={16} aria-hidden="true" />
                </button>
              )}
            </div>
          ))}
          <div className="rep">
            {reponses.length < MAX_REPONSES && (
              <button type="button" className="tool" onClick={() => setReponses((l) => [...l, ''])}>
                <Plus size={16} aria-hidden="true" /> Ajouter une réponse
              </button>
            )}
            <Select
              label="Durée du sondage"
              hideLabel
              size="sm"
              value={duree}
              onChange={(e) => setDuree(Number(e.target.value))}
              options={[1, 3, 7, 14].map((n) => ({ value: n, label: `Pendant ${n} jour${n > 1 ? 's' : ''}` }))}
            />
          </div>
        </fieldset>
      )}
      <div className="ctypes" role="group" aria-label="Type de publication">
        {TYPES.map((t) => {
          const locked = t.organisateur && !canOrganize;
          return (
            <button
              key={t.type}
              type="button"
              className={`ct${locked ? ' lock' : ''}`}
              aria-pressed={type === t.type}
              aria-disabled={locked || undefined}
              aria-describedby={locked ? `tip-${t.type}` : undefined}
              onClick={() => pick(t)}
            >
              {locked ? <Lock size={14} aria-hidden="true" /> : <Icon name={t.icon} size={14} />} {t.label}
              {locked && (
                <span className="tip" role="tooltip" id={`tip-${t.type}`}>
                  Réservé aux organisateurs vérifiés
                </span>
              )}
            </button>
          );
        })}
      </div>
      <div className="tools">
        <input ref={fileRef} type="file" accept={PHOTO_TYPES.join(',')} hidden onChange={choisirPhoto} />
        <button type="button" className="tool" onClick={() => fileRef.current.click()}>
          <Image size={16} aria-hidden="true" /> {photo ? 'Changer la photo' : 'Photo'}
        </button>
        <button type="button" className="tool" onClick={() => setChoixCampagne(true)}>
          <Megaphone size={16} aria-hidden="true" /> {campagne ? 'Changer de campagne' : 'Lier une campagne'}
        </button>
        <span className="count" aria-live="polite">
          {text.length} / {max}
        </span>
        <Button
          variant="navy"
          size="sm"
          icon={state === 'done' ? undefined : Send}
          loading={state === 'sending'}
          loadingText="Envoi…"
          onClick={publish}
          style={state === 'done' ? { background: 'var(--green)' } : undefined}
        >
          {state === 'done' ? '✓ Publié' : 'Publier'}
        </Button>
      </div>
      <CampaignPicker
        open={choixCampagne}
        onClose={() => setChoixCampagne(false)}
        onPick={(c) => {
          setCampagne(c);
          setChoixCampagne(false);
        }}
      />
      <div className="ai" aria-live="polite">
        {ai === 'checking' && (
          <>
            <span className="sp" aria-hidden="true" /> Vérification IA…
          </>
        )}
        {ai?.verdict === 'ok' && (
          <>
            <ShieldCheck size={15} aria-hidden="true" /> Aucun problème détecté
          </>
        )}
        {ai?.verdict === 'revue' && (
          <span style={{ color: 'var(--wait-fg)' }}>
            <ShieldAlert size={15} aria-hidden="true" /> {ai.motif || 'Contenu sensible'} : votre message sera vérifié avant d’être publié
          </span>
        )}
        {ai?.verdict === 'bloque' && (
          <span style={{ color: 'var(--no-fg)' }}>
            <ShieldX size={15} aria-hidden="true" /> {ai.motif || 'Contenu inapproprié'} : ce message sera bloqué, reformulez-le
          </span>
        )}
      </div>
    </div>
  );
}
