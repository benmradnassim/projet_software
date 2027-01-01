import { api, IS_DEMO } from "../../lib/api";

export async function getSmartParticipationOverview() {
  if (IS_DEMO) return { demo: true };
  return api.get("/participation-intelligente/ml/");
}

export async function getSyntheticDemoOverview(filters = {}) {
  if (IS_DEMO) return { demo: true, synthetic: true, modules: {} };
  const params = Object.fromEntries(Object.entries(filters).filter(([, value]) => value));
  return api.get("/participation-intelligente/demo/overview/", { params });
}

export async function getAttendancePrediction(eventId) {
  return api.get(`/participation-intelligente/ml/evenements/${eventId}/attendance-prediction/`);
}

export async function getCapacityForecast(eventId) {
  return api.get(`/participation-intelligente/ml/evenements/${eventId}/capacity-forecast/`);
}
