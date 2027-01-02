import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BadgeCheck,
  Check,
  CircleCheck,
  Megaphone,
  Pencil,
  Plus,
  ScanLine,
  Wallet,
  X,
} from 'lucide-react';
import { useAuth } from '../../../app/AuthContext';
import {
  Avatar,
  Badge,
  BarChart,
  Button,
  DateBadge,
  Icon,
  PageHeader,
  Panel,
  ProgressBar,
  SkeletonList,
  StatCard,
  TodoCards,
  confetti,
  useToast,
} from '../../../design/components';
import { formatTime, percent, tnd } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { deciderDemande, getEvenement, listDemandesRecues } from '../../evenements';
import { getOrgDashboard, listMesCampagnes } from '../api';
import '../campagnes.css';

export default function OrgDashboardPage() {
  const { user } = useAuth();
  const toast = useToast();

  const { data } = useApi(getOrgDashboard, []);

  const {
    data: campagnes,
    loading: campagnesLoading,
    error: campagnesError,
    reload: reloadCampagnes,
  } = useApi(listMesCampagnes, [], []);

  const {
    data: demandes,
    setData: setDemandes,
    loading,
    error: demandesError,
    reload: reloadDemandes,
  } = useApi(listDemandesRecues, [], []);

  const { data: ev } = useApi(() => getEvenement(3), []);
  const [leaving, setLeaving] = useState(null);

  const campagnesEnCours = campagnes.filter(
    (campagne) => campagne.statut === 'en_cours'
  ).length;

  const brouillons = campagnes.filter(
    (campagne) => campagne.statut === 'brouillon'
  ).length;

  const totalCollecte = campagnes.reduce(
    (total, campagne) => total + Number(campagne.montant_collecte ?? 0),
    0
  );

  const objectifsAtteints = campagnes.filter((campagne) =>
    Number(campagne.objectif_montant) > 0
    && Number(campagne.montant_collecte) >= Number(campagne.objectif_montant)
  ).length;

  useEffect(() => {
    const refresh = () => {
      if (!document.hidden) reloadDemandes();
    };

    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [reloadDemandes]);

  const decide = async (d, ok, element) => {
    setLeaving(d.id_liste);

    try {
      await deciderDemande(d.id, ok ? 'acceptee' : 'refusee', d.type_liste);
      if (ok) confetti(element);
      toast(ok ? 'Participation acceptée.' : 'Participation refusée.');

      setTimeout(() => {
        setDemandes((items) => items.filter((item) => item.id_liste !== d.id_liste));
        setLeaving(null);
      }, 450);
    } catch (error) {
      setLeaving(null);
      toast(error.message || "Impossible d'enregistrer la décision.");
    }
  };

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Espace organisateur']}
        title={`Bonjour ${user.prenom}`}
        subtitle={
          <>
            {user.nom_organisation}
            {!campagnesLoading && !campagnesError && (
              <> · {campagnes.length} {campagnes.length === 1 ? 'campagne' : 'campagnes'}</>
            )}
            {' · '}
            <BadgeCheck size={15} aria-hidden="true" /> organisatrice vérifiée
          </>
        }
        actions={
          <Button to="/organisateur/campagnes/nouvelle" icon={Plus}>
            Nouvelle campagne
          </Button>
        }
      />

      {data && (
        <>
          <TodoCards items={data.a_faire} />
          <div className="kpis2">
            {data.kpis.map((k) => (
              <StatCard
                key={k.libelle}
                icon={(props) => <Icon name={k.icone} {...props} />}
                label={k.libelle}
                value={k.valeur}
                suffix={k.unite}
                trend={k.tendance}
              />
            ))}
          </div>
        </>
      )}

      <section
        aria-labelledby="org-campagnes-titre"
        style={{ margin: '20px 0' }}
      >
        <div
          className="row"
          style={{ justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}
        >
          <h2 id="org-campagnes-titre">Mes campagnes</h2>
          <Link className="lnk2" to="/organisateur/campagnes">
            Voir toutes mes campagnes
          </Link>
        </div>

        {campagnesLoading ? (
          <SkeletonList rows={2} />
        ) : campagnesError ? (
          <div role="alert">
            <p>
              {campagnesError.message || 'Impossible de charger les campagnes.'}
            </p>
            <Button size="sm" variant="ghost" onClick={reloadCampagnes}>
              Réessayer
            </Button>
          </div>
        ) : (
          <div className="kpis2" style={{ marginTop: 12 }}>
            <StatCard
              icon={Megaphone}
              label="Campagnes en cours"
              value={campagnesEnCours}
            />
            <StatCard icon={Pencil} label="Brouillons" value={brouillons} />
            <StatCard icon={Wallet} label="Total collecté" value={tnd(totalCollecte)} />
            <StatCard
              icon={CircleCheck}
              label="Objectifs atteints"
              value={objectifsAtteints}
            />
          </div>
        )}
      </section>

      <div className="g2">
        <Panel
          title="Dons des 8 dernières semaines"
          action={data && <Badge tone="ok">{data.graphique.badge}</Badge>}
        >
          {data && (
            <BarChart
              title="Dons par semaine en milliers de TND"
              values={data.graphique.valeurs}
              labels={data.graphique.semaines}
              max={data.graphique.max}
              format={(v) => `${String(v).replace('.', ',')}k`}
            />
          )}
        </Panel>

        <Panel
          title="À valider"
          action={
            <Link className="lnk2" to="/organisateur/demandes">
              Tout voir
            </Link>
          }
        >
          {loading ? (
            <SkeletonList rows={3} />
          ) : demandesError ? (
            <p className="muted" role="alert">
              {demandesError.message || 'Impossible de charger les demandes.'}
            </p>
          ) : demandes.length ? (
            <ul className="list" aria-live="polite">
              {demandes.slice(0, 3).map((d) => (
                <li
                  key={d.id_liste}
                  className={`it${leaving === d.id_liste ? ' leaving' : ''}`}
                >
                  <Avatar
                    name={`${d.prenom || ''} ${d.nom || ''}`.trim()}
                    color={d.couleur}
                  />
                  <div className="gw">
                    <h4>
                      {`${d.prenom || ''} ${d.nom || ''}`.trim() || `Participant #${d.utilisateur}`}
                    </h4>
                    <small>
                      {d.campagne_detail?.titre || d.evenement_detail?.titre || 'Participation'} · {d.type}
                    </small>
                  </div>
                  <button
                    type="button"
                    className="kob"
                    aria-label={`Refuser ${d.nom || 'la participation'}`}
                    disabled={leaving === d.id_liste}
                    onClick={(event) => decide(d, false, event.currentTarget)}
                  >
                    <X size={18} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="okb"
                    aria-label={`Accepter ${d.nom || 'la participation'}`}
                    disabled={leaving === d.id_liste}
                    onClick={(event) => decide(d, true, event.currentTarget)}
                  >
                    <Check size={18} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Toutes les demandes sont traitées. 🎉</p>
          )}
        </Panel>
      </div>

      <Panel
        title="Prochains événements"
        style={{ marginTop: 20 }}
        action={
          <Link className="lnk2" to="/organisateur/evenements">
            Gérer
          </Link>
        }
      >
        {ev && (
          <div className="list">
            <div className="it">
              <DateBadge date={ev.date_evenement} />
              <div className="gw">
                <h4>{ev.titre}</h4>
                <small>
                  {formatTime(ev.date_evenement)} – {ev.heure_fin} · {ev.lieu}
                </small>
                <ProgressBar
                  value={percent(ev.nb_participants, ev.capacite)}
                  label={`${ev.nb_participants} inscrits sur ${ev.capacite}`}
                />
              </div>
              <Badge tone="wait">{demandes.length} en attente</Badge>
              <Button
                variant="navy"
                size="sm"
                icon={ScanLine}
                to="/organisateur/evenements"
              >
                Mode jour J
              </Button>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}