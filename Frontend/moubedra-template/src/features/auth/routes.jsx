import { lazy } from 'react';

const AuthPage = lazy(() => import('./pages/AuthPage.jsx'));
const MotDePasseOubliePage = lazy(() => import('./pages/MotDePasseOubliePage.jsx'));
const ReinitialiserMotDePassePage = lazy(() => import('./pages/ReinitialiserMotDePassePage.jsx'));
const VerifierEmailPage = lazy(() => import('./pages/VerifierEmailPage.jsx'));

/** Routes du module Auth — voir app/routes.jsx pour le format. */
export default [
  { path: '/connexion', element: <AuthPage mode="login" />, layout: 'auth' },
  { path: '/inscription', element: <AuthPage mode="signup" />, layout: 'auth' },
  { path: '/mot-de-passe-oublie', element: <MotDePasseOubliePage />, layout: 'auth' },
  // Liens envoyés par e-mail (voir backend/api/components/utilisateur/securite.py)
  { path: '/reinitialiser-mot-de-passe', element: <ReinitialiserMotDePassePage />, layout: 'auth' },
  { path: '/verifier-email', element: <VerifierEmailPage />, layout: 'auth' },
];
