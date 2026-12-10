import { useMemo, useState } from "react";

function startOfMonth(date) {
  const d = new Date(date);
  d.setDate(1);
  d.setHours(0, 0, 0, 0);
  return d;
}

function monthKey(date) {
  const d = startOfMonth(date);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function monthLabel(key) {
  const [year, month] = key.split("-").map(Number);
  return new Date(year, month - 1, 1).toLocaleDateString("fr-TN", {
    month: "short",
    year: "2-digit",
  });
}

function parseDate(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

/**
 * Évolution du taux d'acceptation des demandes sur 12 mois.
 */
export default function StatusEvolutionChart({ events = [] }) {
  const months = useMemo(() => {
    const dated = events
      .map((ev) => parseDate(ev.date_demande) || parseDate(ev.date_evenement))
      .filter(Boolean);
    const latestTs = dated.length
      ? Math.max(Date.now(), ...dated.map((d) => d.getTime()))
      : Date.now();
    const end = startOfMonth(new Date(latestTs));

    const buckets = [];
    for (let i = 11; i >= 0; i -= 1) {
      const d = new Date(end);
      d.setMonth(end.getMonth() - i);
      const key = monthKey(d);
      buckets.push({
        key,
        label: monthLabel(key),
        acceptees: 0,
        refusees: 0,
        decidees: 0,
        taux: 0,
      });
    }
    const index = new Map(buckets.map((b, i) => [b.key, i]));

    events.forEach((ev) => {
      const when = parseDate(ev.date_demande) || parseDate(ev.date_evenement);
      if (!when) return;
      const key = monthKey(when);
      if (!index.has(key)) return;
      const bucket = buckets[index.get(key)];
      if (ev.statut === "acceptee") bucket.acceptees += 1;
      else if (ev.statut === "refusee") bucket.refusees += 1;
      else return;
      bucket.decidees += 1;
    });

    buckets.forEach((bucket) => {
      bucket.taux = bucket.decidees > 0
        ? Math.round((bucket.acceptees / bucket.decidees) * 100)
        : 0;
    });

    return buckets;
  }, [events]);

  const [activeIdx, setActiveIdx] = useState(null);
  const active = activeIdx != null ? months[activeIdx] : months[months.length - 1];

  const W = 520;
  const H = 220;
  const padL = 36;
  const padR = 16;
  const padT = 18;
  const padB = 42;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const slot = plotW / months.length;
  const points = months.map((month, i) => {
    const cx = padL + slot * i + slot / 2;
    const y = padT + plotH - (month.taux / 100) * (plotH - 4);
    return { month, i, cx, y };
  });

  const linePath = points
    .map((p, i) => `${i === 0 ? "M" : "L"} ${p.cx} ${p.y}`)
    .join(" ");
  const areaPath = points.length
    ? `${linePath} L ${points[points.length - 1].cx} ${padT + plotH} L ${points[0].cx} ${padT + plotH} Z`
    : "";

  return (
    <div className="ev-evo">
      <div className="ev-evo-readout">
        <div>
          <div className="ev-evo-readout-title">Mois {active.label}</div>
          <div className="ev-evo-readout-meta">
            {active.acceptees} acceptée(s) sur {active.decidees} décision(s)
          </div>
        </div>
        <div className="ev-evo-readout-stat">
          <b>{active.taux}%</b>
          <span>acceptation</span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="ev-evo-svg"
        role="img"
        aria-label="Évolution du taux d'acceptation sur 12 mois"
      >
        <defs>
          <linearGradient id="gr-acceptation" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#4f7f42" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#4f7f42" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const gy = padT + plotH - t * (plotH - 4);
          const val = Math.round(100 * t);
          return (
            <g key={t}>
              <line
                x1={padL}
                y1={gy}
                x2={W - padR}
                y2={gy}
                stroke={t === 0 ? "#c9d1cc" : "#e7eae6"}
                strokeDasharray={t === 0 ? undefined : "3 4"}
                strokeWidth="1"
              />
              <text x={padL - 8} y={gy + 4} textAnchor="end" fontSize="11" fill="#556275" fontWeight="600">
                {val}%
              </text>
            </g>
          );
        })}

        {points.map((p) => {
          const hot = activeIdx === p.i || (activeIdx == null && p.i === points.length - 1);
          return (
            <g
              key={p.month.key}
              className={`ev-evo-col${hot ? " is-active" : ""}`}
              tabIndex={0}
              onMouseEnter={() => setActiveIdx(p.i)}
              onMouseLeave={() => setActiveIdx(null)}
              onFocus={() => setActiveIdx(p.i)}
              onBlur={() => setActiveIdx(null)}
              style={{ cursor: "pointer", outline: "none" }}
            >
              <rect
                x={p.cx - slot * 0.34}
                y={padT}
                width={slot * 0.68}
                height={plotH}
                rx="10"
                fill="#f1f3ef"
                opacity={hot ? 1 : 0.55}
              />
              {p.i % 2 === 0 || hot ? (
                <text
                  x={p.cx}
                  y={H - 14 - (p.i % 2 === 1 ? 12 : 0)}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight={hot ? 700 : 600}
                  fill={hot ? "#1f3a6b" : "#556275"}
                >
                  {p.month.label}
                </text>
              ) : null}
            </g>
          );
        })}

        <path d={areaPath} fill="url(#gr-acceptation)" pointerEvents="none" />
        <path d={linePath} fill="none" stroke="#4f7f42" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" pointerEvents="none" />
        {points.map((p) => (
          <circle
            key={`dot-${p.month.key}`}
            cx={p.cx}
            cy={p.y}
            r={activeIdx === p.i ? 4.5 : 3.2}
            fill="#fff"
            stroke="#4f7f42"
            strokeWidth="2"
            pointerEvents="none"
          />
        ))}
      </svg>

      <div className="ev-evo-legend" aria-hidden="true">
        <span><i style={{ background: "#4f7f42" }} /> Taux d’acceptation</span>
        <span><i className="line" /> Évolution mensuelle</span>
      </div>
    </div>
  );
}
