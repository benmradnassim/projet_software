import { useMemo, useState } from 'react';
import { FileSpreadsheet, FileText, Package, PackageCheck, PackageOpen, Pencil, Search, Smartphone, Wallet } from 'lucide-react';
import { jsPDF } from 'jspdf';
import { Badge, Button, DataTable, Input, Modal, PageHeader, Panel, SkeletonList, StatCard, Tabs, Textarea, useToast } from '../../../design/components';
import { formatNumber, tnd } from '../../../lib/format';
import { useApi } from '../../../lib/useApi';
import { NeedsList, getBesoins } from '../../campagnes';
import { confirmerDon, getModesPaiement, getResumeDonsRecus, listDepotsAttendus, listDonsRecus, receptionnerDepot } from '../api';
import '../dons.css';

const MODES = { ...getModesPaiement(), carte: 'Carte' };
const STATUTS = { confirme: ['ok', 'Confirmé'], en_attente: ['wait', 'À vérifier'], refuse: ['grey', 'Refusé'], rembourse: ['grey', 'Remboursé'] };
const EMPTY_FILTERS = { search: '', statut: '', mode_paiement: '', campagne: '', date_debut: '', date_fin: '', minimum: '', maximum: '' };
const dateISO = (value) => String(value || '').slice(0, 10);
const matchesText = (don, search) => {
  const term = search.trim().toLocaleLowerCase('fr');
  if (!term) return true;
  return [don.reference_paiement, don.reference, don.code, don.donateur_nom, don.donateur_email, don.categorie]
    .some((value) => String(value || '').toLocaleLowerCase('fr').includes(term));
};

function exportRows(rows, material) {
  return rows.map((row) => ({
    Référence: row.reference_paiement || row.reference || row.code || '',
    Donateur: row.donateur_nom || '',
    Campagne: row.campagne_titre || '',
    Catégorie: row.categorie || '',
    Type: material ? 'Matériel' : 'Argent',
    Quantité: material ? row.quantite : '',
    Montant_TND: material ? '' : row.montant,
    Mode: material ? '' : MODES[row.mode_paiement] || row.mode_paiement,
    Date: dateISO(material ? row.date_depot : row.date_don),
    Statut: material ? (row.recu ? 'Réceptionné' : 'En attente') : row.statut,
  }));
}

function exportExcel(rows, material) {
  const values = exportRows(rows, material);
  const columns = Object.keys(values[0] || {
    Référence: '',
    Donateur: '',
    Campagne: '',
    Catégorie: '',
    Type: '',
    Quantité: '',
    Montant_TND: '',
    Mode: '',
    Date: '',
    Statut: '',
  });
  const csvCell = (value) => `"${String(value ?? '').replace(/"/g, '""')}"`;
  const content = `\uFEFF${[columns, ...values.map((row) => columns.map((column) => row[column]))]
    .map((row) => row.map(csvCell).join(';'))
    .join('\r\n')}`;
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `dons-${material ? 'materiels' : 'financiers'}-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function exportPdf(rows, material) {
  const pdf = new jsPDF({ orientation: 'landscape' });
  const values = exportRows(rows, material);
  const columns = ['Référence', 'Donateur', 'Campagne', material ? 'Quantité' : 'Montant_TND', 'Date', 'Statut'];
  const widths = [35, 40, 75, 35, 35, 35];
  const lineHeight = 8;
  const drawHeader = (y) => {
    pdf.setFont('helvetica', 'bold');
    let x = 14;
    columns.forEach((column, index) => {
      pdf.text(column, x, y);
      x += widths[index];
    });
    pdf.setFont('helvetica', 'normal');
  };
  pdf.setFontSize(9);
  pdf.text(`Dons ${material ? 'matériels' : 'financiers'} reçus`, 14, 14);
  let y = 24;
  drawHeader(y);
  y += lineHeight;
  values.forEach((row) => {
    if (y > 190) {
      pdf.addPage();
      y = 16;
      drawHeader(y);
      y += lineHeight;
    }
    const data = [
      String(row.Référence),
      String(row.Donateur),
      String(row.Campagne),
      String(material ? row.Quantité : row.Montant_TND),
      String(row.Date),
      String(row.Statut),
    ];
    let x = 14;
    data.forEach((value, index) => {
      pdf.text(value.slice(0, 35), x, y);
      x += widths[index];
    });
    y += lineHeight;
  });
  pdf.save(`dons-${material ? 'materiels' : 'financiers'}-${new Date().toISOString().slice(0, 10)}.pdf`);
}

export default function ReceivedDonationsPage() {
  const toast = useToast();
  const [tab, setTab] = useState('money');
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [donAverifier, setDonAverifier] = useState(null);
  const [depotAverifier, setDepotAverifier] = useState(null);
  const [conforme, setConforme] = useState(false);
  const [commentaire, setCommentaire] = useState('');
  const [verificationEnCours, setVerificationEnCours] = useState(false);
  const apiFilters = tab === 'money' ? {
    ...(filters.search ? { search: filters.search } : {}),
    ...(filters.statut ? { statut: filters.statut } : {}),
    ...(filters.mode_paiement ? { mode_paiement: filters.mode_paiement } : {}),
    ...(filters.campagne ? { campagne: filters.campagne } : {}),
    ...(filters.date_debut ? { date_debut: filters.date_debut } : {}),
    ...(filters.date_fin ? { date_fin: filters.date_fin } : {}),
    ...(tab === 'money' && filters.minimum ? { montant_min: filters.minimum } : {}),
    ...(tab === 'money' && filters.maximum ? { montant_max: filters.maximum } : {}),
  } : {};
  const { data: dons, loading, error: donsError, setData, reload: reloadDons } = useApi(
    () => listDonsRecus(apiFilters),
    [tab, filters.search, filters.statut, filters.mode_paiement, filters.campagne, filters.date_debut, filters.date_fin, filters.minimum, filters.maximum],
    [],
  );
  const { data: resume, reload: reloadResume } = useApi(getResumeDonsRecus, []);
  const materielFilters = tab === 'mat' ? {
    ...(filters.search ? { search: filters.search } : {}),
    ...(filters.statut ? { statut: filters.statut } : {}),
    ...(filters.campagne ? { campagne: filters.campagne } : {}),
    ...(filters.date_debut ? { date_debut: filters.date_debut } : {}),
    ...(filters.date_fin ? { date_fin: filters.date_fin } : {}),
    ...(filters.minimum ? { quantite_min: filters.minimum } : {}),
    ...(filters.maximum ? { quantite_max: filters.maximum } : {}),
  } : {};
  const { data: depots, loading: depotsLoading, error: depotsError, setData: setDepots, reload: reloadDepots } = useApi(
    () => listDepotsAttendus(materielFilters),
    [tab, filters.search, filters.statut, filters.campagne, filters.date_debut, filters.date_fin, filters.minimum, filters.maximum],
    [],
  );
  const { data: besoins } = useApi(() => getBesoins(1), []);

  const filteredDons = useMemo(() => dons.filter((don) => {
    const date = dateISO(don.date_don);
    const amount = Number(don.montant || 0);
    return matchesText(don, filters.search)
      && (!filters.statut || don.statut === filters.statut)
      && (!filters.mode_paiement || don.mode_paiement === filters.mode_paiement)
      && (!filters.campagne || String(don.campagne) === filters.campagne)
      && (!filters.date_debut || date >= filters.date_debut)
      && (!filters.date_fin || date <= filters.date_fin)
      && (!filters.minimum || amount >= Number(filters.minimum))
      && (!filters.maximum || amount <= Number(filters.maximum));
  }), [dons, filters]);

  const filteredDepots = useMemo(() => depots.filter((depot) => {
    const date = dateISO(depot.date_depot);
    const quantity = Number(depot.quantite || 0);
    const status = depot.recu ? 'confirme' : 'en_attente';
    return matchesText(depot, filters.search)
      && (!filters.statut || status === filters.statut)
      && (!filters.campagne || String(depot.campagne) === filters.campagne)
      && (!filters.date_debut || date >= filters.date_debut)
      && (!filters.date_fin || date <= filters.date_fin)
      && (!filters.minimum || quantity >= Number(filters.minimum))
      && (!filters.maximum || quantity <= Number(filters.maximum));
  }), [depots, filters]);

  const campaigns = [...new Map(
    (tab === 'money' ? dons : depots).map((don) => [String(don.campagne), don.campagne_titre]),
  ).entries()];
  const activeRows = tab === 'money' ? filteredDons : filteredDepots;
  const setFilter = (key) => (event) => setFilters((state) => ({ ...state, [key]: event.target.value }));

  const openVerification = (don) => {
    setDonAverifier(don);
    setDepotAverifier(null);
    setConforme(false);
    setCommentaire('');
  };

  const verify = async () => {
    if (!donAverifier || !conforme) return;
    setVerificationEnCours(true);
    try {
      await confirmerDon(donAverifier.id, commentaire.trim());
      setData((rows) => rows.map((don) => (don.id === donAverifier.id ? { ...don, statut: 'confirme', commentaire_verification: commentaire.trim() } : don)));
      setDonAverifier(null);
      reloadResume();
      toast('Don vérifié et confirmé.');
    } catch (err) {
      toast(err.message || 'Impossible de confirmer ce don.');
    } finally {
      setVerificationEnCours(false);
    }
  };

  const receive = async (depot, note) => {
    setVerificationEnCours(true);
    try {
      await receptionnerDepot(depot.id, note);
      setDepots((rows) => rows.map((row) => (row.id === depot.id ? { ...row, recu: true } : row)));
      setDepotAverifier(null);
      reloadResume();
      toast('Réception confirmée, le donateur est prévenu');
    } catch (err) {
      toast(err.message || 'Impossible de confirmer la réception.');
    } finally {
      setVerificationEnCours(false);
    }
  };

  return (
    <div className="pg">
      <PageHeader
        crumbs={['Mes actions', 'Dons reçus']}
        title="Dons reçus"
        subtitle="Recherchez, vérifiez et exportez les dons reçus."
        actions={
          <>
            <Button variant="ghost" size="sm" icon={FileText} onClick={() => exportPdf(activeRows, tab === 'mat')}>
              PDF
            </Button>
            <Button variant="ghost" size="sm" icon={FileSpreadsheet} onClick={() => exportExcel(activeRows, tab === 'mat')}>
              Excel (CSV)
            </Button>
          </>
        }
      />
      {resume && (
        <div className="kpis2">
          <StatCard icon={Wallet} label="Collecté (total)" value={`${formatNumber(resume.collecte)} TND`} />
          <StatCard icon={Smartphone} label="D17 à vérifier" value={String(resume.d17_a_verifier)} />
          <StatCard icon={Package} label="Articles reçus" value={String(resume.articles_recus)} />
          <StatCard icon={PackageOpen} label="Dépôts attendus" value={String(depots.filter((depot) => !depot.recu).length)} />
        </div>
      )}
      <Tabs
        label="Type de don"
        value={tab}
        onChange={(value) => {
          setTab(value);
          setFilters(EMPTY_FILTERS);
        }}
        tabs={[
          { key: 'money', label: 'Argent', icon: Wallet },
          { key: 'mat', label: 'Matériel', icon: Package, count: depots.filter((depot) => !depot.recu).length },
        ]}
      >
        <Panel title="Recherche et filtres">
          <div className="don-filters">
            <div className="don-search">
              <Input
                label="Recherche avancée"
                type="search"
                placeholder="Référence, donateur ou catégorie"
                value={filters.search}
                onChange={setFilter('search')}
              />
              <Search size={18} aria-hidden="true" />
            </div>
            {tab === 'money' && (
              <label className="don-filter-field">
                <span>Mode de don</span>
                <select value={filters.mode_paiement} onChange={setFilter('mode_paiement')} className="sel2">
                  <option value="">Tous les modes</option>
                  {Object.entries(MODES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            )}
            <label className="don-filter-field">
              <span>Statut</span>
              <select value={filters.statut} onChange={setFilter('statut')} className="sel2">
                <option value="">Tous les statuts</option>
                <option value="en_attente">En attente</option>
                <option value="confirme">Confirmé / réceptionné</option>
              </select>
            </label>
            <label className="don-filter-field">
              <span>Campagne</span>
              <select value={filters.campagne} onChange={setFilter('campagne')} className="sel2">
                <option value="">Toutes les campagnes</option>
                {campaigns.map(([id, title]) => <option key={id} value={id}>{title || `Campagne ${id}`}</option>)}
              </select>
            </label>
            <Input label="Date depuis" type="date" value={filters.date_debut} onChange={setFilter('date_debut')} />
            <Input label="Date jusqu’au" type="date" value={filters.date_fin} min={filters.date_debut || undefined} onChange={setFilter('date_fin')} />
            <Input
              label={tab === 'money' ? 'Montant min. (TND)' : 'Quantité min.'}
              type="number"
              min="0"
              step={tab === 'money' ? '0.001' : '1'}
              value={filters.minimum}
              onChange={setFilter('minimum')}
            />
            <Input
              label={tab === 'money' ? 'Montant max. (TND)' : 'Quantité max.'}
              type="number"
              min="0"
              step={tab === 'money' ? '0.001' : '1'}
              value={filters.maximum}
              onChange={setFilter('maximum')}
            />
            <Button variant="ghost" size="sm" onClick={() => setFilters(EMPTY_FILTERS)}>Effacer les filtres</Button>
          </div>
        </Panel>
        {tab === 'money' ? (
          <Panel>
            {loading ? (
              <SkeletonList />
            ) : donsError ? (
              <p role="alert">{donsError.message || 'Impossible de charger les dons.'} <Button size="sm" variant="ghost" onClick={reloadDons}>Réessayer</Button></p>
            ) : (
              <DataTable
                caption="Dons en argent reçus"
                rows={filteredDons}
                columns={[
                  { key: 'reference', header: 'Référence', render: (don) => don.reference_paiement || '—' },
                  { key: 'donateur', header: 'Donateur', render: (don) => <b style={{ color: 'var(--navy)' }}>{don.donateur_nom}</b> },
                  { key: 'campagne', header: 'Campagne', render: (don) => <>{don.campagne_titre}<small className="don-category">{don.categorie}</small></> },
                  { key: 'date', header: 'Date', render: (don) => dateISO(don.date_don) || '—' },
                  { key: 'mode', header: 'Mode', render: (don) => MODES[don.mode_paiement] || don.mode_paiement },
                  { key: 'montant', header: 'Montant', render: (don) => <b>{tnd(don.montant)}</b> },
                  {
                    key: 'statut',
                    header: 'Statut',
                    render: (don) => {
                      const [tone, label] = STATUTS[don.statut] || ['grey', don.statut];
                      return <Badge tone={tone}>{label}</Badge>;
                    },
                  },
                  {
                    key: 'action',
                    header: <span className="sr-only">Action</span>,
                    align: 'right',
                    render: (don) => don.statut === 'en_attente' && (
                      <Button variant="navy" size="sm" onClick={() => openVerification(don)} aria-label={`Vérifier le don de ${don.donateur_nom}`}>
                        Vérifier
                      </Button>
                    ),
                  },
                ]}
                empty={<p className="don-empty">Aucun don ne correspond à ces filtres.</p>}
              />
            )}
          </Panel>
        ) : (
          <div className="g2">
            <Panel title="Dépôts attendus" action={<Badge tone="wait">{filteredDepots.filter((depot) => !depot.recu).length}</Badge>}>
              {depotsLoading ? <SkeletonList /> : depotsError ? (
                <p role="alert">{depotsError.message || 'Impossible de charger les dons matériels.'} <Button size="sm" variant="ghost" onClick={reloadDepots}>Réessayer</Button></p>
              ) : <ul className="list">
                {filteredDepots.map((depot) => (
                  <li className="it" key={depot.id}>
                    <span className="ic2" style={{ background: 'var(--info-bg)', color: 'var(--navy)' }} aria-hidden="true">
                      <Package size={19} />
                    </span>
                    <div className="gw">
                      <h4>{depot.articles}</h4>
                      <small>{depot.donateur_nom} · {depot.quand} · {depot.code} · {depot.quantite} article(s)</small>
                      <small className="don-category">{depot.campagne_titre}</small>
                    </div>
                    {depot.recu ? (
                      <Badge tone="ok">✓ Réceptionné</Badge>
                    ) : (
                      <Button
                        variant="navy"
                        size="sm"
                        icon={PackageCheck}
                        onClick={() => {
                          setDepotAverifier(depot);
                          setDonAverifier(null);
                          setConforme(false);
                          setCommentaire('');
                        }}
                      >
                        Vérifier
                      </Button>
                    )}
                  </li>
                ))}
                {!filteredDepots.length && <li className="don-empty">Aucun dépôt ne correspond à ces filtres.</li>}
              </ul>}
            </Panel>
            <Panel title="Besoins de « Cartable »">
              <NeedsList besoins={besoins} />
              <Button variant="ghost" size="sm" block icon={Pencil} style={{ marginTop: 12 }} onClick={() => toast('Modification des besoins : bientôt disponible')}>
                Modifier les besoins
              </Button>
            </Panel>
          </div>
        )}
      </Tabs>
      <Modal
        open={!!donAverifier || !!depotAverifier}
        onClose={() => {
          if (!verificationEnCours) {
            setDonAverifier(null);
            setDepotAverifier(null);
          }
        }}
        title={depotAverifier ? 'Vérifier le don matériel' : 'Vérifier les informations du don'}
        actions={
          <>
            <Button variant="ghost" onClick={() => { setDonAverifier(null); setDepotAverifier(null); }} disabled={verificationEnCours}>Annuler</Button>
            <Button
              variant="navy"
              onClick={() => (depotAverifier ? receive(depotAverifier, commentaire.trim()) : verify())}
              disabled={!conforme || verificationEnCours}
            >
              {verificationEnCours ? 'Validation…' : depotAverifier ? 'Confirmer la réception' : 'Confirmer le don'}
            </Button>
          </>
        }
      >
        {depotAverifier ? (
          <div className="don-verification">
            <dl>
              <div><dt>Donateur</dt><dd>{depotAverifier.donateur_nom}{depotAverifier.donateur_email ? ` · ${depotAverifier.donateur_email}` : ''}</dd></div>
              <div><dt>Campagne / catégorie</dt><dd>{depotAverifier.campagne_titre || 'En attente d’affectation'} · {depotAverifier.categorie || '—'}</dd></div>
              <div><dt>Articles / quantité</dt><dd>{depotAverifier.articles} · {depotAverifier.quantite}</dd></div>
              <div><dt>État / remise</dt><dd>{depotAverifier.etat || '—'} · {depotAverifier.remise || '—'}</dd></div>
              <div><dt>Code de dépôt</dt><dd>{depotAverifier.code}</dd></div>
            </dl>
            <label className="don-confirm-check">
              <input type="checkbox" checked={conforme} onChange={(event) => setConforme(event.target.checked)} />
              <span>J’ai contrôlé les articles, leur quantité, leur état et leur campagne; la réception est conforme.</span>
            </label>
            <Textarea label="Note de vérification (facultative)" rows={3} maxLength={1000} value={commentaire} onChange={(event) => setCommentaire(event.target.value)} />
          </div>
        ) : donAverifier && (
          <div className="don-verification">
            <dl>
              <div><dt>Donateur</dt><dd>{donAverifier.donateur_nom}{donAverifier.donateur_email ? ` · ${donAverifier.donateur_email}` : ''}</dd></div>
              <div><dt>Campagne / catégorie</dt><dd>{donAverifier.campagne_titre} · {donAverifier.categorie}</dd></div>
              <div><dt>Montant et mode</dt><dd>{tnd(donAverifier.montant)} · {MODES[donAverifier.mode_paiement]}</dd></div>
              <div><dt>Référence</dt><dd>{donAverifier.reference_paiement || 'Aucune référence fournie'}</dd></div>
              <div><dt>Date du don</dt><dd>{dateISO(donAverifier.date_don) || '—'}</dd></div>
            </dl>
            <label className="don-confirm-check">
              <input type="checkbox" checked={conforme} onChange={(event) => setConforme(event.target.checked)} />
              <span>J’ai contrôlé la référence, le montant, le mode de paiement, le donateur et la campagne ; les informations sont conformes.</span>
            </label>
            <Textarea
              label="Note de vérification (facultative)"
              rows={3}
              maxLength={1000}
              value={commentaire}
              onChange={(event) => setCommentaire(event.target.value)}
              placeholder="Ex. Référence reçue et montant confirmé."
            />
          </div>
        )}
      </Modal>
    </div>
  );
}
