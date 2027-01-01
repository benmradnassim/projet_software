import { api } from '../../lib/api';

export function getRecommendations() {
  return api.get('/recommandations/', { params: { limit: 8 } });
}

export function getInterestPreferences() {
  return api.get('/recommandations/interests/');
}

export function saveInterestPreferences(interests) {
  return api.put('/recommandations/interests/', { interests });
}

export function sendRecommendationFeedback(sessionId, item, value) {
  return api.post('/recommandations/feedback/', {
    session_id: sessionId,
    type: item.type,
    id: item.id,
    value,
  });
}

export function recordRecommendationImpressions(sessionId, items) {
  if (!sessionId || !items?.length) return Promise.resolve(null);
  return api.post('/recommandations/impressions/', { session_id: sessionId, items });
}
