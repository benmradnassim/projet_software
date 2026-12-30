import { useEffect } from 'react';
import AuthAside from './AuthAside';
import '../auth.css';

/** Mise en page des écrans d'authentification secondaires (mot de passe oublié, vérification de l'e-mail…). */
export default function AuthShell({ title, children }) {
  useEffect(() => {
    document.title = `${title} — moubedra`;
    return () => {
      document.title = 'moubedra — La solidarité fait grandir nos horizons';
    };
  }, [title]);

  return (
    <div className="auth">
      <AuthAside variant="login" />
      <div className="aright">
        <div className="aform">{children}</div>
      </div>
    </div>
  );
}
