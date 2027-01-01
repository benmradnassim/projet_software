/**
 * API publique du module « auth ».
 * Les autres features importent UNIQUEMENT depuis ce fichier, jamais ses fichiers internes.
 */
export * from './api';
export { DEMO_USERS, GOUVERNORATS } from './mockData';
export { default as CameraVisage } from './components/CameraVisage';
