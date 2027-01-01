import { api, IS_DEMO, unwrapList } from "../../lib/api";

export async function getQrSecurityData() {
  if (IS_DEMO) return { demo: true, stats: null, attempts: [] };
  const [stats, attempts, observationGroups] = await Promise.all([
    api.get("/participation-intelligente/qr-attempts/stats/"),
    api.get("/participation-intelligente/qr-attempts/"),
    api.get("/participation-intelligente/ml/qr-observation-groups/"),
  ]);
  const groups = observationGroups.groups || [];
  return { demo: groups.some((group) => group.demo), stats, attempts: unwrapList(attempts), observationGroups: groups };
}

export async function reviewQrObservationGroup(groupKey, decision, reason) {
  return api.post(`/participation-intelligente/ml/qr-observation-groups/${groupKey}/review/`, { decision, reason });
}
