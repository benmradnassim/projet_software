import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { BriefcaseBusiness, Cpu, Dumbbell, GraduationCap, HeartHandshake, HeartPulse, Landmark, Leaf, MapPinned, Palette, Sprout, UsersRound } from 'lucide-react';
import { Badge, Panel, SkeletonList } from '../../design/components';
import { useApi } from '../../lib/useApi';
import {
  getInterestPreferences,
  getRecommendations,
  recordRecommendationImpressions,
  saveInterestPreferences,
  sendRecommendationFeedback,
} from './api';
import './recommendations.css';

function formatDate(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium' }).format(new Date(value));
}

const INTEREST_ICONS = {
  Leaf, Cpu, GraduationCap, Dumbbell, HeartPulse, Palette, HeartHandshake,
  BriefcaseBusiness, Landmark, Sprout, MapPinned, UsersRound,
};

export default function RecommendationsPanel() {
  const recorded = useRef(new Set());
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState([]);
  const [notice, setNotice] = useState('');
  const [feedbackBusy, setFeedbackBusy] = useState('');
  const { data, loading, error, setData, reload } = useApi(getRecommendations, [], {
    mode: 'general', personalized: false, results: [],
  });
  const interests = useApi(getInterestPreferences, [], { categories: [], selected: [] });

  useEffect(() => {
    if (interests.data?.selected) setSelected(interests.data.selected);
  }, [interests.data]);

  useEffect(() => {
    if (!data?.session_id || !data?.results?.length || typeof IntersectionObserver === 'undefined') return undefined;
    const pending = new Set();
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting || entry.intersectionRatio < 0.5) continue;
        const node = entry.target;
        const key = `${data.session_id}:${node.dataset.recommendationKey}`;
        if (!recorded.current.has(key)) {
          recorded.current.add(key);
          pending.add({ type: node.dataset.type, id: Number(node.dataset.id), position: Number(node.dataset.position) });
        }
        observer.unobserve(node);
      }
      if (pending.size) {
        const batch = [...pending];
        pending.clear();
        recordRecommendationImpressions(data.session_id, batch).catch(() => {});
      }
    }, { threshold: 0.5 });
    document.querySelectorAll('[data-recommendation-key]').forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [data]);

  const toggleInterest = (key) => {
    setSelected((current) => current.includes(key)
      ? current.filter((value) => value !== key)
      : [...current, key]);
    setNotice('');
  };

  const saveInterests = async () => {
    setSaving(true);
    setNotice('');
    try {
      const result = await saveInterestPreferences(selected);
      interests.setData((current) => ({ ...current, selected: result.selected }));
      setNotice('Vos centres d’intérêt sont enregistrés.');
      setEditing(false);
      reload();
    } catch {
      setNotice('Enregistrement impossible. Réessayez.');
    } finally {
      setSaving(false);
    }
  };

  const feedback = async (item, value) => {
    const key = `${item.type}:${item.id}`;
    setFeedbackBusy(key);
    setNotice('');
    try {
      await sendRecommendationFeedback(data.session_id, item, value);
      setData((current) => ({ ...current, results: current.results.filter((row) => `${row.type}:${row.id}` !== key) }));
      setNotice(value === 'hidden' ? 'Recommandation masquée.' : 'Merci, cette recommandation ne vous sera plus proposée.');
    } catch {
      setNotice('Votre retour n’a pas pu être enregistré. Réessayez.');
    } finally {
      setFeedbackBusy('');
    }
  };

  const renderItems = (items) => items.length ? (
    <ul className="list reco-list">
      {items.map((item, index) => {
        const date = item.date_start || item.date;
        const location = [item.city, formatDate(date)].filter(Boolean).join(' · ');
        const key = `${item.type}:${item.id}`;
        return (
          <li className="reco-item" key={key} data-recommendation-key={key} data-type={item.type} data-id={item.id} data-position={index + 1}>
            {item.image && <img className="reco-image" src={item.image} alt="" loading="lazy" />}
            <div className="reco-content">
              <Link to={item.url} className="reco-title">{item.title}</Link>
              <small>{item.category ? `${item.category} · ` : ''}{location}</small>
              <p className="reco-explanation">{item.explanation}</p>
              <div className="reco-actions">
                <Link to={item.url} className="reco-link">Voir les détails</Link>
                <button type="button" onClick={() => feedback(item, 'not_interested')} disabled={feedbackBusy === key}>Pas intéressé</button>
                <button type="button" onClick={() => feedback(item, 'hidden')} disabled={feedbackBusy === key}>Masquer</button>
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  ) : <p className="reco-empty">Aucun résultat dans cette section pour le moment.</p>;

  const all = data?.results || [];
  const events = all.filter((item) => item.type === 'evenement');
  const campaigns = all.filter((item) => item.type === 'campagne');

  return (
    <Panel title="Découvrir" className="recommendations-panel">
      <section className="reco-interests" aria-labelledby="reco-interests-title">
        <div className="reco-interest-heading">
          <div>
            <span className="eyebrow">Personnalisez votre découverte</span>
            <h4 id="reco-interests-title">Mes centres d’intérêt</h4>
          </div>
          <button className="reco-edit-button" type="button" onClick={() => setEditing((value) => !value)}>
            {editing ? 'Fermer' : 'Modifier'}
          </button>
        </div>
        {!editing ? (
          <div className="reco-interest-selected">
            {selected.length ? interests.data.categories.filter((item) => selected.includes(item.key)).map((item) => (
              <span className="reco-interest-tag" key={item.key}>{item.name}</span>
            )) : <span className="muted">Choisissez quelques thèmes pour adapter vos découvertes.</span>}
          </div>
        ) : (
          <>
            {interests.loading ? <SkeletonList /> : interests.error ? (
              <p className="reco-empty" role="alert">Impossible de charger vos centres d’intérêt.</p>
            ) : (
              <div className="reco-interest-grid">
                {interests.data.categories.map((item) => {
                  const active = selected.includes(item.key);
                  const InterestIcon = INTEREST_ICONS[item.icon] || Leaf;
                  return (
                    <button key={item.key} type="button" className={`reco-interest-option${active ? ' selected' : ''}`} aria-pressed={active} onClick={() => toggleInterest(item.key)}>
                      <span className="reco-interest-icon" aria-hidden="true"><InterestIcon size={17} /></span>
                      <span><b>{item.name}</b><small>{item.description}</small></span>
                      <span className="reco-check" aria-hidden="true">{active ? '✓' : '+'}</span>
                    </button>
                  );
                })}
              </div>
            )}
            <div className="reco-save-row">
              <span className="muted">{selected.length} thème{selected.length === 1 ? '' : 's'} sélectionné{selected.length === 1 ? '' : 's'}</span>
              <button className="reco-save-button" type="button" onClick={saveInterests} disabled={saving || interests.loading}>
                {saving ? 'Enregistrement…' : 'Enregistrer mes choix'}
              </button>
            </div>
          </>
        )}
        {notice && <p className="reco-notice" role="status">{notice}</p>}
      </section>

      <div className="reco-results-heading">
        <div><span className="eyebrow">Sélection pour vous</span><h4>À découvrir</h4></div>
        {data?.mode === 'personalized' && <Badge tone="ok">PairwiseRanker validé</Badge>}
        {data?.mode === 'preferences' && <Badge tone="grey">Selon vos préférences</Badge>}
        {data?.mode === 'general' && <Badge tone="grey">Classement général</Badge>}
      </div>
      {data?.message && <p className="muted reco-mode-message">{data.message}</p>}
      {loading ? <SkeletonList /> : error ? (
        <p role="alert" className="muted">Impossible de charger les recommandations. Réessayez plus tard.</p>
      ) : (
        <div className="reco-sections">
          <section><h5>Événements recommandés</h5>{renderItems(events)}</section>
          <section><h5>Campagnes recommandées</h5>{renderItems(campaigns)}</section>
        </div>
      )}
    </Panel>
  );
}
