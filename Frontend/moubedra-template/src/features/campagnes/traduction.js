import vocabulaire from './vocabulaire.json';

import modeleUrl from './derja.onnx?url';

import wasmUrl from '../../../node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm?url';


let moteur = null;


async function chargerModele() {

  if (!moteur) {

    moteur = (async () => {

      const ort = await import('onnxruntime-web/wasm');

      ort.env.wasm.numThreads = 1;

      ort.env.wasm.proxy = false;

      const reponse = await fetch(wasmUrl);

      if (!reponse.ok) {

        throw new Error(
          'Impossible de charger WebAssembly.'
        );

      }

      const binaire = new Uint8Array(
        await reponse.arrayBuffer()
      );

      if (
        binaire[0] !== 0 ||
        binaire[1] !== 97 ||
        binaire[2] !== 115 ||
        binaire[3] !== 109
      ) {

        throw new Error(
          'Le fichier WebAssembly reçu est invalide.'
        );

      }

      ort.env.wasm.wasmBinary = binaire;

      const session =
        await ort.InferenceSession.create(
          modeleUrl,
          {
            executionProviders: ['wasm']
          }
        );

      console.log(
        '✅ Modèle Derja AI chargé avec succès'
      );

      return { ort, session };

    })().catch((erreur) => {

      moteur = null;

      console.error(
        'Erreur ONNX Runtime',
        erreur
      );

      throw erreur;

    });

  }

  return moteur;

}


// Nettoyage identique à celui du notebook

function nettoyerTexte(texte) {

  return String(texte || '')
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/[.,!?]/g, '')
    .trim()
    .replace(/\s+/g, ' ');

}


// Formulations autorisées

const phrasesAutorisees = new Set(
  vocabulaire.phrases || []
);


// Traduction d'une phrase

export async function traduireDerja(texte) {

  const phrase = nettoyerTexte(texte);

  if (!phrase) {
    return null;
  }

  if (!vocabulaire.phrases?.length) {

    throw new Error(
      'Le vocabulaire ne contient pas les formulations autorisées.'
    );

  }


  // Éviter une traduction incorrecte
  // pour les formulations non maîtrisées
if (!phrasesAutorisees.has(phrase)) {
    return null;
}


  const {
    fr,
    tn,
    longueur,
    pad,
    bos,
    eos,
    unk
  } = vocabulaire;


  const mots = phrase.split(' ');


  if (mots.length >= longueur) {
    return null;
  }


  // Conversion des mots en identifiants

  const indices = mots.map((mot) => {

    const index = fr.indexOf(mot);

    return index === -1 ? unk : index;

  });


  if (indices.includes(unk)) {
    return null;
  }


  indices.push(eos);


  while (indices.length < longueur) {
    indices.push(pad);
  }


  const { ort, session } = await chargerModele();


  // Préparation des entrées du réseau neuronal

  const source = new ort.Tensor(
    'int64',
    BigInt64Array.from(
      indices,
      (valeur) => BigInt(valeur)
    ),
    [1, longueur]
  );


  const prefixe = new BigInt64Array(longueur);

  prefixe[0] = BigInt(bos);


  const resultat = [];


  // Génération mot par mot

  for (let i = 0; i < longueur; i++) {

    const entree = new ort.Tensor(
      'int64',
      prefixe,
      [1, longueur]
    );


    const sorties = await session.run({

      source,

      prefixe: entree

    });


    const logits = sorties.logits;

    const tailleVocabulaire = logits.dims[2];

    const debut = i * tailleVocabulaire;


    let meilleurIndex = 0;

    let meilleurScore = -Infinity;


    for (
      let j = 0;
      j < tailleVocabulaire;
      j++
    ) {

      const score = logits.data[debut + j];

      if (score > meilleurScore) {

        meilleurScore = score;

        meilleurIndex = j;

      }

    }


    // Fin de traduction

    if (meilleurIndex === eos) {

      return resultat.length
        ? resultat.join(' ')
        : null;

    }


    // Vérification de la sortie

    if (
      meilleurIndex === pad ||
      meilleurIndex === bos ||
      meilleurIndex === unk ||
      !tn[meilleurIndex]
    ) {

      return null;

    }


    resultat.push(
      tn[meilleurIndex]
    );


    if (i + 1 < longueur) {

      prefixe[i + 1] = BigInt(meilleurIndex);

    }

  }


  return null;

}


// Traduction du titre et de la description

export async function traduireCampagne(campagne) {

  const titre = await traduireDerja(
    campagne.titre
  );

  const description = await traduireDerja(
    campagne.description
  );

  return {

    titre,

    description

  };

}