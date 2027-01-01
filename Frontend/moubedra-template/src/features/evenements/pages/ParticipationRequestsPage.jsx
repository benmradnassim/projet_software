import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Camera, CameraOff, Check, CheckCheck, Clock3, QrCode, ShieldAlert, X } from 'lucide-react';
import { Avatar, Badge, Button, DataTable, EmptyState, Input, PageHeader, Panel, Select, SkeletonList, confetti, useToast } from '../../../design/components';
import { useApi } from '../../../lib/useApi';
import { deciderDemande, listDemandesRecues, listPresenceHistory, verifyParticipationQr } from '../api';
import '../evenements.css';

const TYPES = { benevole: 'Bénévole', don_materiel: 'Don matériel', accompagnement: 'Accompagnement', autre: 'Autre' };
const nomComplet = (d) => `${d.prenom || ''} ${d.nom || ''}`.trim() || d.utilisateur_nom || `Participant #${d.utilisateur}`;

/**
 * Demandes de participation reçues (événements et campagnes) :
 * accepter (le QR code est généré), refuser, tout accepter, et vérifier un QR code le jour J.
 * `?evenement=<id>` limite la liste aux demandes d'un événement.
 */
export default function ParticipationRequestsPage() {
  const toast = useToast();
  const [searchParams] = useSearchParams();
  const eventFilter = searchParams.get('evenement') || '';
  const [statut, setStatut] = useState('en_attente');
  const [dateDebut, setDateDebut] = useState('');
  const [dateFin, setDateFin] = useState('');
  const filters = {
    ...(statut ? { statut } : {}),
    ...(dateDebut ? { date_demande__date__gte: dateDebut } : {}),
    ...(dateFin ? { date_demande__date__lte: dateFin } : {}),
    ...(eventFilter ? { evenement: eventFilter } : {}),
  };
  const { data: rows, loading, error, reload, setData } = useApi(
    () => listDemandesRecues(filters),
    [eventFilter, statut, dateDebut, dateFin],
    [],
  );
  const [flash, setFlash] = useState({});
  const [processing, setProcessing] = useState({});
  const [qrCode, setQrCode] = useState('');
  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState('');
  const videoRef = useRef(null);
  const {
    data: history,
    loading: historyLoading,
    error: historyError,
    reload: reloadHistory,
  } = useApi(() => listPresenceHistory(eventFilter ? { evenement: eventFilter } : {}), [eventFilter], []);

  // Les demandes arrivent pendant que l'onglet est ouvert : on recharge au retour sur la page.
  useEffect(() => {
    const refresh = () => {
      if (!document.hidden) reload();
    };
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [reload]);

  const decide = async (d, ok, el) => {
    setProcessing((state) => ({ ...state, [d.id_liste]: true }));
    try {
      const result = await deciderDemande(d.id, ok ? 'acceptee' : 'refusee', d.type_liste);
      if (ok && el) confetti(el);
      setFlash((state) => ({ ...state, [d.id_liste]: ok ? 'ok-flash' : 'no-flash' }));
      setTimeout(() => setFlash((state) => ({ ...state, [d.id_liste]: `${state[d.id_liste]} leaving` })), 250);
      setTimeout(() => setData((items) => items.filter((item) => item.id_liste !== d.id_liste)), 700);
      toast(ok
        ? (result?.email_envoye === false
          ? `${result.email_message} 20 points ont été attribués.`
          : result?.email_mode === 'test'
            ? `${result.email_message} 20 points ont été attribués.`
            : `Participation acceptée. ${result?.email_envoye ? 'E-mail envoyé ; 20 points attribués.' : ''}`)
        : 'Participation refusée.');
      return true;
    } catch (err) {
      toast(err.message || "Impossible d'enregistrer la décision.");
      return false;
    } finally {
      setProcessing((state) => ({ ...state, [d.id_liste]: false }));
    }
  };

  const acceptAll = async () => {
    const pending = rows.filter((d) => d.statut === 'en_attente');
    const results = await Promise.all(pending.map((d) => decide(d, true)));
    if (results.every(Boolean) && pending.length) toast('Toutes les demandes en attente sont acceptées.');
  };
  const demandesEnAttente = rows.filter((d) => d.statut === 'en_attente');

  const verifyCode = useCallback(async (rawCode) => {
    if (!rawCode.trim()) return;
    setVerifying(true);
    setVerifyResult(null);
    try {
      const res = await verifyParticipationQr(rawCode.trim());
      setVerifyResult(res);
      if (res?.valide) {
        toast(res.message || 'Présence confirmée.');
        reloadHistory();
      }
    } catch (err) {
      setVerifyResult({ valide: false, detail: err.message || 'Vérification impossible.' });
    } finally {
      setVerifying(false);
    }
  }, [reloadHistory, toast]);

  const onVerify = (e) => {
    e.preventDefault();
    verifyCode(qrCode);
  };

  useEffect(() => {
    if (!cameraOn) return undefined;
    let active = true;
    let stream;
    let timer;

    const scan = async () => {
      if (!active || !videoRef.current) return;
      try {
        const codes = await detector.detect(videoRef.current);
        const code = codes.find((item) => item.rawValue)?.rawValue;
        if (code) {
          setQrCode(code);
          setCameraOn(false);
          setCameraError('');
          await verifyCode(code);
          return;
        }
      } catch {
        setCameraError('Lecture du QR impossible. Saisissez le code manuellement.');
        setCameraOn(false);
        return;
      }
      timer = window.setTimeout(scan, 250);
    };

    let detector;
    const start = async () => {
      if (!('BarcodeDetector' in window) || !navigator.mediaDevices?.getUserMedia) {
        setCameraError('La lecture caméra n’est pas prise en charge ici. Saisissez le code manuellement.');
        setCameraOn(false);
        return;
      }
      try {
        detector = new window.BarcodeDetector({ formats: ['qr_code'] });
        const media = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
        if (!active) {
          media.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = media;
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        scan();
      } catch (err) {
        setCameraError(err.message || 'Impossible d’accéder à la caméra.');
        setCameraOn(false);
      }
    };

    start();
    return () => {
      active = false;
      window.clearTimeout(timer);
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, [cameraOn, verifyCode]);

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Mes actions', 'Demandes de participation']}
        title="Demandes de participation"
        subtitle={eventFilter
          ? 'Consultez et traitez les demandes pour cet événement.'
          : 'Consultez et filtrez les demandes de participation à vos campagnes et événements.'}
        actions={
          <>
            {eventFilter && <Button variant="ghost" size="sm" to="/organisateur/demandes">Toutes les demandes</Button>}
            <Button variant="ghost" size="sm" icon={ShieldAlert} to="/organisateur/securite-qr">Sécurité QR</Button>
            <Button variant="navy" size="sm" icon={CheckCheck} onClick={acceptAll} disabled={!demandesEnAttente.length}>
              Tout accepter ({demandesEnAttente.length})
            </Button>
          </>
        }
      />
      <Panel>
        <div className="row" style={{ gap: 12, marginBottom: 18, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div style={{ minWidth: 190 }}>
            <Select
              label="Statut"
              value={statut}
              onChange={(e) => setStatut(e.target.value)}
              options={[
                { value: 'en_attente', label: 'En attente' },
                { value: '', label: 'Tous les statuts' },
                { value: 'acceptee', label: 'Acceptée' },
                { value: 'refusee', label: 'Refusée' },
                { value: 'annulee', label: 'Annulée' },
              ]}
            />
          </div>
          <div style={{ minWidth: 180 }}>
            <Input label="Demandées depuis" type="date" value={dateDebut} onChange={(e) => setDateDebut(e.target.value)} />
          </div>
          <div style={{ minWidth: 180 }}>
            <Input label="Demandées jusqu’au" type="date" min={dateDebut || undefined} value={dateFin} onChange={(e) => setDateFin(e.target.value)} />
          </div>
        </div>
        {loading ? (
          <SkeletonList />
        ) : error ? (
          <EmptyState image="campagnes" title="Demandes indisponibles" text={error.message || 'Impossible de charger les demandes.'} />
        ) : rows.length ? (
          <DataTable
            caption="Demandes de participation filtrées"
            rows={rows}
            rowKey="id_liste"
            rowClassName={(d) => flash[d.id_liste]}
            columns={[
              {
                key: 'nom',
                header: 'Participant·e',
                render: (d) => (
                  <div className="row" style={{ gap: 10 }}>
                    <Avatar name={nomComplet(d)} color={d.couleur} size={36} />
                    <div>
                      <b style={{ color: 'var(--navy)' }}>{nomComplet(d)}</b>
                      <small style={{ display: 'block', color: 'var(--muted)' }}>{d.telephone}</small>
                    </div>
                  </div>
                ),
              },
              {
                key: 'objet',
                header: 'Demande pour',
                render: (d) => (
                  <span>
                    {d.campagne_detail?.titre || d.evenement_detail?.titre || 'Objet introuvable'}
                    <small style={{ display: 'block', color: 'var(--muted)' }}>{d.type_liste === 'campagne' ? 'Campagne' : 'Événement'}</small>
                  </span>
                ),
              },
              { key: 'type', header: 'Type', render: (d) => <span>{TYPES[d.type] || d.type || '—'}</span> },
              { key: 'motif', header: 'Message', render: (d) => <span style={{ color: 'var(--muted)', fontSize: 14 }}>{d.motif || '—'}</span> },
              { key: 'date', header: 'Demandé', render: (d) => <span className="muted">{d.date_demande ? new Date(d.date_demande).toLocaleDateString('fr-TN') : '—'}</span> },
              {
                key: 'actions',
                header: 'Décision',
                align: 'right',
                render: (d) => d.statut === 'en_attente' ? (
                  <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
                    <button type="button" className="kob" aria-label={`Refuser ${nomComplet(d)}`} disabled={processing[d.id_liste]} onClick={() => decide(d, false)}>
                      <X size={18} aria-hidden="true" />
                    </button>
                    <button type="button" className="okb" aria-label={`Accepter ${nomComplet(d)}`} disabled={processing[d.id_liste]} onClick={(e) => decide(d, true, e.currentTarget)}>
                      <Check size={18} aria-hidden="true" />
                    </button>
                  </div>
                ) : <Badge tone={d.statut === 'acceptee' ? 'ok' : d.statut === 'refusee' ? 'no' : 'grey'}>{d.statut}</Badge>,
              },
            ]}
          />
        ) : (
          <EmptyState image="campagnes" title="Aucune demande en attente" text="Les nouvelles demandes apparaîtront ici." />
        )}
      </Panel>

      <Panel style={{ marginTop: 18 }}>
        <h2 style={{ fontSize: 20, display: 'flex', gap: 8, alignItems: 'center' }}>
          <QrCode size={20} aria-hidden="true" /> Vérifier un QR code
        </h2>
        <p className="muted" style={{ marginTop: 4 }}>Le jour J, saisissez le code présenté par le participant pour confirmer sa présence.</p>
        <form className="row" style={{ gap: 8, alignItems: 'flex-end', flexWrap: 'wrap', marginTop: 10 }} onSubmit={onVerify}>
          <div style={{ flex: 1, minWidth: 240 }}>
            <Input label="Code QR" value={qrCode} onChange={(e) => setQrCode(e.target.value)} placeholder="Collez le code QR" />
          </div>
          <Button type="submit" icon={QrCode} loading={verifying} loadingText="Vérification…">
            Vérifier
          </Button>
          <Button type="button" variant="ghost" icon={cameraOn ? CameraOff : Camera} onClick={() => { setCameraError(''); setCameraOn((value) => !value); }}>
            {cameraOn ? 'Arrêter la caméra' : 'Scanner avec la caméra'}
          </Button>
        </form>
        {cameraError && <p role="alert" style={{ color: 'var(--danger, #b42318)', marginTop: 10 }}>{cameraError}</p>}
        {cameraOn && <video ref={videoRef} muted playsInline style={{ display: 'block', width: 'min(100%, 420px)', marginTop: 14, borderRadius: 12, background: '#111' }} />}
        {verifyResult && (
          <div style={{ marginTop: 12 }} role="status">
            <Badge tone={verifyResult.valide ? 'ok' : 'no'}>{verifyResult.valide ? 'Valide' : 'Invalide'}</Badge>
            <p style={{ marginTop: 8 }}>{verifyResult.message || verifyResult.detail}</p>
          </div>
        )}
      </Panel>

      <Panel style={{ marginTop: 18 }} title="Historique des présences" action={<Button variant="ghost" size="sm" onClick={reloadHistory}>Actualiser</Button>}>
        {historyLoading ? (
          <SkeletonList rows={2} />
        ) : historyError ? (
          <p role="alert" className="muted">{historyError.message || 'Impossible de charger l’historique.'}</p>
        ) : history.length ? (
          <ul className="list">
            {history.map((item) => (
              <li className="it" key={`${item.type_liste}-${item.id}`}>
                <span className="ic2" style={{ background: 'var(--ok-bg)', color: 'var(--ok-fg)' }}><Clock3 size={18} aria-hidden="true" /></span>
                <div className="gw">
                  <h4>{item.participant_nom || item.utilisateur_nom || nomComplet(item)}</h4>
                  <small>{item.campagne_detail?.titre || item.evenement_detail?.titre || 'Participation'} · {item.type_liste === 'campagne' ? 'Campagne' : 'Événement'}</small>
                </div>
                <Badge tone="ok">{item.date_arrivee ? new Date(item.date_arrivee).toLocaleString('fr-TN') : 'Présence confirmée'}</Badge>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="Aucune présence enregistrée" text="Les pointages réussis apparaîtront ici." />
        )}
      </Panel>
    </div>
  );
}
