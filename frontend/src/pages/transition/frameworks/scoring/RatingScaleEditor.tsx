import type { Scoring } from "../../../../lib/frameworks";

const PALETTE = ["#1B7F31", "#1C5E63", "#1F3A8A", "#D2731F", "#C8281E", "#6366F1", "#0D9488", "#9A5218"];

export function RatingScaleEditor({
  scoring,
  change,
  locked,
}: {
  scoring: Scoring;
  change: (s: Scoring) => void;
  locked: boolean;
}) {
  const sMin = 0; // the engine scores 0 to 100 only
  const sMax = 100;
  const span = sMax - sMin;
  const grades = scoring.grades; // as stored (the API keeps them high to low): sorting while typing moves rows under the cursor

  const distributeEvenly = () => {
    const count = Math.max(2, grades.length);
    const step = (sMax - sMin) / count;
    const next = grades.map((g, idx) => ({
      ...g,
      min: idx === count - 1 ? sMin : Number((sMax - (idx + 1) * step).toFixed(2)),
    }));
    change({ ...scoring, grades: next });
  };

  const addLabel = () => {
    if (grades.length >= 10) return;
    const count = grades.length + 1;
    const step = (sMax - sMin) / count;
    const expanded = [
      ...grades,
      { grade: `Tier ${count}`, min: sMin, code: `T${count}`, color: null, description: null },
    ].map((g, idx) => ({
      ...g,
      min: idx === count - 1 ? sMin : Number((sMax - (idx + 1) * step).toFixed(2)),
    }));
    change({ ...scoring, grades: expanded });
  };

  const removeLabel = (index: number) => {
    if (grades.length <= 2) return;
    const remaining = grades.filter((_, idx) => idx !== index);
    remaining[remaining.length - 1] = { ...remaining[remaining.length - 1], min: sMin };
    change({ ...scoring, grades: remaining });
  };

  const editGrade = (index: number, patch: Partial<Scoring["grades"][number]>) => {
    const next = grades.map((g, idx) => (idx === index ? { ...g, ...patch } : g));
    change({ ...scoring, grades: next });
  };

  // Proportional scale segments from low -> high
  const asc = [...grades].sort((a, b) => a.min - b.min); // the bar reads low to high even while a minimum is mid-edit
  const segments = asc.map((g, idx) => {
    const upper = idx < asc.length - 1 ? asc[idx + 1].min : sMax;
    const widthPct = Math.max(0, ((upper - g.min) / span) * 100);
    return { grade: g.grade, min: g.min, widthPct, color: PALETTE[(asc.length - 1 - idx) % PALETTE.length] };
  });

  return (
    <section aria-label="Rating Scale" className="ra-scale-sec">
      <div className="fw-section-head">
        <h2>Rating Scale</h2>
        {!locked && (
          <div style={{ display: "flex", gap: 6 }}>
            <button type="button" className="secondary" onClick={distributeEvenly}>Evenly distribute</button>
            <button type="button" className="secondary" disabled={grades.length >= 10} onClick={addLabel}>+ Add label</button>
          </div>
        )}
      </div>
      <p className="help-text">
        Define 2–10 rating labels on the 0 to 100 scale. The bottom label must sit at 0.
      </p>

      <div className="ra-scale-bar" role="img" aria-label="Proportional rating scale">
        {segments.map((seg) => (
          <div
            key={`${seg.grade}-${seg.min}`}
            className="ra-scale-seg"
            style={{ width: `${seg.widthPct}%`, background: seg.color }}
            title={`${seg.grade}: ≥ ${seg.min}`}
          >
            {seg.widthPct >= 10 ? seg.grade : ""}
          </div>
        ))}
      </div>

      <div className="fw-scroll">
        <table className="data-table">
          <thead>
            <tr><th>Rating label</th><th>Minimum (points)</th>{!locked && <th />}</tr>
          </thead>
          <tbody>
            {grades.map((g, i) => (
              <tr key={i}>
                <td>
                  <input aria-label={`Grade ${i + 1}`} value={g.grade} disabled={locked} onChange={(e) => editGrade(i, { grade: e.target.value })} />
                </td>
                <td>
                  <input
                    type="number"
                    aria-label={`Minimum of grade ${g.grade}`}
                    value={g.min}
                    disabled={locked || i === grades.length - 1}
                    onChange={(e) => editGrade(i, { min: Number(e.target.value) })}
                  />
                </td>
                {!locked && (
                  <td>
                    <button
                      type="button"
                      className="secondary"
                      aria-label={`Remove grade ${g.grade}`}
                      disabled={grades.length <= 2}
                      onClick={() => removeLabel(i)}
                    >
                      Remove
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
