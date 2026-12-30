import { useMemo, useState } from "react";

function shortTitle(text, max = 28) {
  if (!text) return "Événement";
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function barTone(pct) {
  if (pct >= 80) return "ok";
  if (pct >= 40) return "info";
  return "wait";
}

function advice(item) {
  if (item.en_attente > 0) return `${item.en_attente} demande(s) à traiter`;
  if (item.taux_remplissage >= 80) return "Presque complet — surveillez les places";
  if (item.taux_remplissage < 50) return "À promouvoir pour remplir les places";
  return "Remplissage sain";
}

/**
 * Graphique métier organisateur : remplissage horizontal par événement.
 */
export default function FillRateChart({ events = [] }) {
  const series = useMemo(
    () => [...events].sort((a, b) => (b.taux_remplissage || 0) - (a.taux_remplissage || 0)),
    [events],
  );
  const [activeId, setActiveId] = useState(null);
  const active = series.find((e) => e.id === activeId) || series[0];

  if (!series.length) {
    return (
      <div className="ev-fill ev-fill--empty" aria-label="Aperçu du remplissage des événements">
        <div className="ev-fill-readout">
          <div>
            <div className="ev-fill-readout-title">Votre remplissage</div>
            <div className="ev-fill-readout-meta">Les places prises apparaissent ici</div>
          </div>
          <div className="ev-fill-readout-stat">
            <b>0%</b>
            <span>0 / 0 places</span>
          </div>
        </div>
        <div className="ev-fill-placeholder" aria-hidden="true">
          {[68, 42, 24].map((width, index) => (
            <div className="ev-fill-placeholder-row" key={width}>
              <span className={`ev-fill-placeholder-name ev-fill-placeholder-name--${index + 1}`} />
              <span className="ev-fill-placeholder-track">
                <i style={{ width: `${width}%` }} />
              </span>
            </div>
          ))}
        </div>
        <div className="ev-fill-legend" aria-hidden="true">
          <span><i className="ok" /> ≥ 80% presque plein</span>
          <span><i className="info" /> 40–79% en cours</span>
          <span><i className="wait" /> &lt; 40% à promouvoir</span>
        </div>
      </div>
    );
  }

  return (
    <div className="ev-fill">
      {active && (
        <div className="ev-fill-readout">
          <div>
            <div className="ev-fill-readout-title">{active.titre}</div>
            <div className="ev-fill-readout-meta">{advice(active)}</div>
          </div>
          <div className="ev-fill-readout-stat">
            <b>{active.taux_remplissage}%</b>
            <span>{active.nb_participants}/{active.capacite} places</span>
          </div>
        </div>
      )}

      <div className="ev-fill-list" role="list" aria-label="Remplissage par événement">
        {series.map((item) => {
          const tone = barTone(item.taux_remplissage || 0);
          const hot = (active?.id ?? null) === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="listitem"
              className={`ev-fill-row${hot ? " is-active" : ""}`}
              onMouseEnter={() => setActiveId(item.id)}
              onFocus={() => setActiveId(item.id)}
              onClick={() => setActiveId(item.id)}
            >
              <div className="ev-fill-row-top">
                <span className="ev-fill-name">{shortTitle(item.titre)}</span>
                <span className="ev-fill-values">
                  {item.en_attente > 0 && <em className="wait">{item.en_attente} att.</em>}
                  <b>{item.taux_remplissage}%</b>
                </span>
              </div>
              <div className={`ev-fill-track ${tone}`} aria-hidden="true">
                <span style={{ width: `${Math.max(3, Math.min(100, item.taux_remplissage || 0))}%` }} />
              </div>
            </button>
          );
        })}
      </div>

      <div className="ev-fill-legend" aria-hidden="true">
        <span><i className="ok" /> ≥ 80% presque plein</span>
        <span><i className="info" /> 40–79% en cours</span>
        <span><i className="wait" /> &lt; 40% à promouvoir</span>
      </div>
    </div>
  );
}
