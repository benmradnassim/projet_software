import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowRight, CircleAlert, CircleCheck, LoaderCircle } from 'lucide-react';
import { Button } from '../../../design/components';
import AuthShell from '../components/AuthShell';
import { verifierEmail } from '../api';

/** /verifier-email?jeton=… : lien d'activation reçu par e-mail après l'inscription. */
export default function VerifierEmailPage() {
  const [params] = useSearchParams();
  const jeton = params.get('jeton');
  const [etat, setEtat] = useState(jeton ? { status: 'loading' } : { status: 'error', message: 'Lien incomplet : ouvrez le lien reçu par e-mail.' });
  const envoye = useRef(false);

  useEffect(() => {
    // Une seule requête, même si React monte l'effet deux fois en développement.
    if (!jeton || envoye.current) return;
    envoye.current = true;
    verifierEmail(jeton)
      .then((res) => setEtat({ status: 'ok', message: res.message }))
      .catch((err) => setEtat({ status: 'error', message: err.message }));
  }, [jeton]);

  return (
    <AuthShell title="Vérification de l’e-mail">
      <div className="pane" aria-live="polite">
        {etat.status === 'loading' && (
          <>
            <h1>
              <LoaderCircle size={28} className="spin" aria-hidden="true" style={{ verticalAlign: '-4px', marginRight: 8 }} />
              Vérification en cours…
            </h1>
            <p className="sub2">Un instant, nous activons votre compte.</p>
          </>
        )}
        {etat.status === 'ok' && (
          <>
            <h1>
              <CircleCheck size={28} aria-hidden="true" style={{ verticalAlign: '-4px', marginRight: 8, color: 'var(--green)' }} />
              Compte activé
            </h1>
            <p className="sub2">{etat.message}</p>
            <Button size="wide" variant="navy" to="/connexion" iconRight={ArrowRight}>
              Se connecter
            </Button>
          </>
        )}
        {etat.status === 'error' && (
          <>
            <h1>
              <CircleAlert size={28} aria-hidden="true" style={{ verticalAlign: '-4px', marginRight: 8, color: 'var(--orange)' }} />
              Lien non valide
            </h1>
            <p className="sub2">{etat.message}</p>
            <p className="sub2">
              Pour recevoir un nouveau lien, essayez de vous connecter puis cliquez sur « Renvoyer le lien ».
            </p>
            <p className="switch">
              <Link className="lnk" to="/connexion">
                Aller à la connexion
              </Link>
            </p>
          </>
        )}
      </div>
    </AuthShell>
  );
}
