import { useEffect, useState } from 'react';

import {
  BrainCircuit,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
} from 'lucide-react';

import { Button } from '../../../design/components';

import { classerCampagne } from '../api';


export default function ClassementAdmin({
  form,
  setForm,
  saving,
}) {

  const {
    titre,
    description,
    categorie,
  } = form;

  const [etat, afficher] = useState({});

  const cle = JSON.stringify([
    titre,
    description,
  ]);


  // Analyse automatique

  useEffect(() => {

    if (
      !titre.trim() &&
      !description.trim()
    ) {
      return;
    }

    let actif = true;

    const timer = setTimeout(async () => {

      try {

        const data = await classerCampagne(
          titre,
          description
        );

        if (actif) {

          afficher({
            cle,
            data,
          });

        }

      } catch (e) {

        if (actif) {

          afficher({

            cle,

            erreur:
              e.message ||
              'Analyse indisponible.',

          });

        }

      }

    }, 650);

    return () => {

      actif = false;

      clearTimeout(timer);

    };

  }, [titre, description, cle]);


  if (
    !titre.trim() &&
    !description.trim()
  ) {
    return null;
  }


  const data =
    etat.cle === cle
      ? etat.data
      : null;

  const choix = data?.categorie;

  const identique =
    choix === categorie;


  // Appliquer la catégorie dans le formulaire
// Rechercher et sélectionner un mot dans le formulaire

function selectionnerMot(mot) {

  const normaliser = (texte) =>
    texte
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase();

  const champs = [
    'admin-description',
    'admin-titre',
  ];

  for (const id of champs) {

    const champ = document.getElementById(id);

    if (!champ) continue;

    const texte = normaliser(champ.value);

    const recherche = normaliser(mot);

    const position = texte.indexOf(recherche);

    if (position !== -1) {

      champ.focus({
        preventScroll: true,
      });

      champ.setSelectionRange(
        position,
        position + mot.length
      );

      champ.scrollIntoView({
        behavior: 'smooth',
        block: 'center',
      });

      return;
    }

  }

}
  function appliquer() {

    if (!choix) return;

    setForm((ancien) => ({

      ...ancien,

      categorie: choix,

    }));

  }


  return (

    <section
      style={{
        marginTop: 20,
        padding: 22,
        borderRadius: 20,
        background:
          'linear-gradient(135deg, #102649, #24477a)',
        color: 'white',
        boxShadow:
          '0 12px 30px #11294425',
      }}
    >

      {/* En-tête */}

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          marginBottom: 16,
        }}
      >

        <BrainCircuit
          size={31}
          color="#a8f1db"
        />

        <div>

          <strong
            style={{
              fontSize: 19,
              color: 'white',
            }}
          >
            Classification intelligente
          </strong>

          <div
            style={{
              fontSize: 12,
              color: '#cbdcf5',
            }}
          >
            TF-IDF + Logistic Regression
          </div>

        </div>

      </div>


      {/* Chargement */}

      {etat.cle !== cle && (

        <div role="status">

          <Sparkles size={17} />

          {' '}Analyse en cours…

        </div>

      )}


      {/* Erreur */}

      {etat.cle === cle && etat.erreur && (

        <div
          role="alert"
          style={{
            color: '#ffd1bc',
          }}
        >

          {etat.erreur}

        </div>

      )}


      {/* Texte insuffisant */}

      {data && !choix && (

        <p style={{ color: 'white' }}>

          Le texte contient trop peu de termes
          reconnus. Vérifiez la catégorie manuellement.

        </p>

      )}


      {/* Résultats */}

      {choix && (

        <>

          <div
            role="status"
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: 12,
              borderRadius: 12,
              marginBottom: 16,

              background: identique
                ? '#169b722e'
                : '#ffb15a26',

              color: identique
                ? '#a9f5d6'
                : '#ffce99',
            }}
          >

            {identique ? (

              <CheckCircle2 size={20} />

            ) : (

              <AlertTriangle size={20} />

            )}

            {identique

              ? 'Catégorie cohérente avec la suggestion'

              : 'Différence de catégorie détectée'}

          </div>


          {/* Comparaison des catégories */}

          <div
            style={{
              display: 'grid',
              gridTemplateColumns:
                'repeat(auto-fit, minmax(140px, 1fr))',
              gap: 12,
              marginBottom: 18,
            }}
          >

            <div
              style={{
                padding: 14,
                borderRadius: 14,
                background: '#ffffff12',
              }}
            >

              <small>
                Catégorie actuelle
              </small>

              <div
                style={{
                  fontSize: 20,
                  fontWeight: 700,
                }}
              >
                {categorie || 'Aucune'}
              </div>

            </div>

            <div
              style={{
                padding: 14,
                borderRadius: 14,
                background: '#ffffff12',
              }}
            >

              <small>
                Suggestion IA
              </small>

              <div
                style={{
                  fontSize: 20,
                  fontWeight: 700,
                  color: '#a8f1db',
                }}
              >
                {choix}
              </div>

            </div>

          </div>


          {/* Trois meilleures catégories */}

          {data.scores
            .slice(0, 3)
            .map((item, index) => (

              <div
                key={item.nom}
                style={{
                  marginBottom: 14,
                }}
              >

                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: 6,
                  }}
                >

                  <span>
                    {item.nom}
                  </span>

                  <b>
                    {(item.score * 100)
                      .toFixed(1)
                      .replace('.', ',')} %
                  </b>

                </div>

                <div
                  style={{
                    height: 9,
                    background: '#ffffff20',
                    borderRadius: 20,
                    overflow: 'hidden',
                  }}
                >

                  <div
                    style={{
                      width:
                        item.score * 100 + '%',

                      height: '100%',

                      borderRadius: 20,

                      background:
                        index === 0
                          ? '#a8f1db'
                          : '#8fb7ef',

                      transition:
                        'width 0.8s ease',
                    }}
                  />

                </div>

              </div>

            ))}

          {/* Explication des termes */}

          <div
            style={{
              marginTop: 18,
              marginBottom: 10,
            }}
          >
            <small>
              Termes ayant influencé la suggestion
            </small>
          </div>


          {/* Mots-clés interactifs */}

          <div
            style={{
              display: 'flex',
              gap: 8,
              flexWrap: 'wrap',
              marginBottom: 18,
            }}
          >

            {data.termes.map((mot) => (

              <button
                key={mot}
                type="button"
                className="iaMotCle"
                onClick={() => selectionnerMot(mot)}
                title={`Localiser "${mot}" dans la campagne`}
              >
                🔍 {mot}
              </button>

            ))}

          </div>


          {/* Appliquer la suggestion */}

          {!identique && (

            <Button
              type="button"
              variant="white"
              disabled={saving}
              onClick={appliquer}
            >
              Appliquer la suggestion
            </Button>

          )}

        </>

      )}


      {/* Information sur le modèle */}

      <div
        style={{
          marginTop: 14,
          fontSize: 12,
          color: '#cbdcf5',
        }}
      >

        Score expérimental. Vérifiez la suggestion
        avant d'enregistrer la campagne.

      </div>

    </section>

  );

}
