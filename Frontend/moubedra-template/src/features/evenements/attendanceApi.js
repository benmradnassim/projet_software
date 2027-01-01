import { api, IS_DEMO } from "../../lib/api";

export async function getEventAttendance(eventId) {
  if (IS_DEMO) return { demo: true };
  return api.get(`/participation-intelligente/evenements/${eventId}/pointage/`);
}

export async function closeEventAttendance(eventId) {
  return api.post(`/participation-intelligente/evenements/${eventId}/cloturer-pointage/`, {});
}

export async function confirmEventAbsences(eventId, participationIds) {
  return api.post(`/participation-intelligente/evenements/${eventId}/absences-confirmees/`, {
    participation_ids: participationIds,
  });
}

export async function getEventRegistrationClosure(eventId) {
  if (IS_DEMO) return { demo: true, inscriptions_cloturees: false };
  return api.get(`/participation-intelligente/evenements/${eventId}/cloture-inscriptions/`);
}

export async function closeEventRegistrations(eventId) {
  return api.post(`/participation-intelligente/evenements/${eventId}/cloture-inscriptions/`, {});
}
