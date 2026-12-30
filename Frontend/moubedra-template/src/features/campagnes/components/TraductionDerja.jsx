import { useState } from 'react';

import {
  Languages,
  Sparkles,
  Copy,
  Check,
  LoaderCircle,
  ArrowRightLeft
} from 'lucide-react';

import {
  Button,
  Modal
} from '../../../design/components/index.js';

import { traduireCampagne } from '../traduction';

import './TraductionDerja.css';


export default function TraductionDerja({
  campagne
}) {

  const [open, setOpen] = useState(false);

  const [loading, setLoading] = useState(false);

  const [resultat, setResultat] = useState(null);

  const [erreur, setErreur] = useState('');

  const [copie, setCopie] = useState(false);


  // Traduction automatique

  async function traduire() {

    setOpen(true);

    if (resultat || loading) return;

    setLoading(true);

    setErreur('');

    try {

      const data = await traduireCampagne(
        campagne
      );

      setResultat(data);

    } catch (error) {

      console.error(
        'Erreur traduction Derja',
        error
      );

      setErreur(
        error.message ||
        'Impossible de charger le modèle IA.'
      );

    } finally {

      setLoading(false);

    }

  }


  // Copier la traduction

  async function copier() {

    if (!resultat) return;

    const texte = [
      resultat.titre,
      resultat.description
    ]
      .filter(Boolean)
      .join('\n\n');

    try {

      await navigator.clipboard.writeText(texte);

      setCopie(true);

      setTimeout(() => {
        setCopie(false);
      }, 2000);

    } catch {

      setErreur(
        'Impossible de copier la traduction.'
      );

    }

  }


  return (

    <>

      {/* Bouton de traduction */}

      <Button
        size="sm"
        variant="ghost"
        icon={Languages}
        onClick={traduire}
      >
        🇹🇳 Traduire en Derja
      </Button>


      {/* Fenêtre principale */}

      <Modal
        open={open}
        onClose={() => setOpen(false)}
        width={900}
        title="Traduction intelligente"
      >

        {open && (

          <div className="derjaContainer">

            {/* En-tête */}

            <div className="derjaHeader">

              <div className="derjaLogo">

                <Languages size={32} />

              </div>

              <div>

                <h2>
                  Moubedra Derja AI
                </h2>

                <p>
                  Le dialecte tunisien au service
                  de la solidarité
                </p>

              </div>

              <Sparkles
                className="derjaSpark"
                size={28}
              />

            </div>


            {/* Animation de chargement */}

            {loading && (

              <div
                className="derjaLoading"
                role="status"
              >

                <LoaderCircle
                  size={48}
                  className="derjaSpinner"
                />

                <h3>
                  Traduction en cours...
                </h3>

                <p>
                  Analyse du texte par le réseau neuronal
                </p>

                <div className="derjaLoadingBar">
                  <span />
                </div>

              </div>

            )}


            {/* Gestion des erreurs */}

            {erreur && (

              <div
                className="derjaError"
                role="alert"
              >

                {erreur}

              </div>

            )}


            {/* Résultats de traduction */}

            {!loading && resultat && (

              <>

                <div className="derjaGrid">

                  {/* Partie française */}

                  <div className="derjaCard">

                    <div className="derjaLanguage">

                      🇫🇷 Français

                    </div>

                    <h3>
                      {campagne.titre}
                    </h3>

                    <p>
                      {campagne.description}
                    </p>

                  </div>


                  {/* Icône centrale */}

                  <div className="derjaExchange">

                    <ArrowRightLeft size={22} />

                  </div>


                  {/* Partie tunisienne */}

                  <div className="derjaCard derjaArabic">

                    <div className="derjaLanguage">

                      🇹🇳 تونسي

                    </div>


                    {resultat.titre ? (

                      <h3
                        dir="rtl"
                        lang="aeb"
                      >

                        {resultat.titre}

                      </h3>

                    ) : (

                      <p className="derjaUnavailable">

                        Titre non pris en charge
                        par le modèle actuel.

                      </p>

                    )}


                    {resultat.description ? (

                      <p
                        dir="rtl"
                        lang="aeb"
                      >

                        {resultat.description}

                      </p>

                    ) : (

                      <p className="derjaUnavailable">

                        Cette description ne fait pas
                        encore partie des formulations
                        maîtrisées par le modèle.

                      </p>

                    )}

                  </div>

                </div>


                {/* Bouton de copie */}

                {(resultat.titre ||
                  resultat.description) && (

                  <div className="derjaActions">

                    <button
                      type="button"
                      onClick={copier}
                    >

                      {copie ? (

                        <Check size={18} />

                      ) : (

                        <Copy size={18} />

                      )}

                      {copie
                        ? 'Traduction copiée'
                        : 'Copier la traduction'}

                    </button>

                  </div>

                )}

              </>

            )}


            {/* Informations du modèle */}

            <div className="derjaFooter">

              <Sparkles size={17} />

              <span>

                GRU + Attention · Traduction
                expérimentale en dialecte tunisien

              </span>

            </div>

          </div>

        )}

      </Modal>

    </>

  );

}