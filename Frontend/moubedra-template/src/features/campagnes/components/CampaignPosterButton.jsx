import { useRef, useState } from 'react';
import { QrCode } from 'lucide-react';
import { QRCodeCanvas } from 'qrcode.react';
import { Button, Modal } from '../../../design/components';
import CampaignJourneyButton from '../components/CampaignJourneyButton';
export default function CampaignPosterButton({ campagne }) {
  const [ouvert, setOuvert] = useState(false);
  const qr = useRef(null);

 const chemin = `/campagnes/${campagne.id}`;
  const adresse = new URL(chemin, window.location.origin).href;
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(
    window.location.hostname
  );

  const telecharger = () => {
    if (!qr.current) return;

    const lien = document.createElement('a');
    lien.href = qr.current.toDataURL('image/png');
    lien.download = `campagne-${campagne.id}-qr.png`;
    lien.click();
  };

  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        icon={QrCode}
        onClick={() => setOuvert(true)}
      >
        Affiche QR
      </Button>

      <Modal
        open={ouvert}
        onClose={() => setOuvert(false)}
        title="QR de la campagne"
      >
        <p><strong>{campagne.titre}</strong></p>

      <div className="campaign-qr-scanner">
     <QRCodeCanvas ref={qr} value={adresse} size={224} marginSize={4} />
      </div>

        {local && (
          <p className="muted">
            Cette adresse locale fonctionne sur cet ordinateur. Pour la scanner
            avec un téléphone, ouvre Moubedra depuis une adresse accessible sur le téléphone.
          </p>
        )}

        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <Button variant="ghost" onClick={telecharger}>
            Télécharger le QR
          </Button>

        </div>
      </Modal>
    </>
  );
}