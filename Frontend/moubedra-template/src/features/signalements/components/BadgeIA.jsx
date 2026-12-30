import { AlertTriangle } from "lucide-react";

const LIBELLES = {
  autre: "Autre",
  insultes: "Insultes",
  expressions_vulgaires: "Expressions vulgaires",
  harcelement: "Harcèlement",
  menaces: "Menaces",
  discrimination: "Discrimination",
  discours_haineux: "Discours haineux",
};

export default function BadgeIA({ categorie, aVerifier }) {
  if (!categorie) return null;

  return (
    <div style={{ display: "flex", gap: 8, margin: "6px 0" }}>
      <span style={{ background: "#e8eefc", color: "#1e3a8a",
                     padding: "2px 8px", borderRadius: 12 }}>
        IA : {LIBELLES[categorie] ?? categorie}
      </span>
      {aVerifier && (
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4,
                       background: "#fef3c7", color: "#92400e",
                       padding: "2px 8px", borderRadius: 12 }}>
          <AlertTriangle size={14} aria-hidden="true" />
          À vérifier
        </span>
      )}
    </div>
  );
}