import "./ui.css";

const R = 6;
const AROUND = 2 * Math.PI * R;

/** How far something is, as a ring the size of an icon. The text beside it says the count. */
export const Ring = ({ percent }: { percent: number }) => (
  <svg className="ui-ring" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
    <circle cx="8" cy="8" r={R} />
    <circle cx="8" cy="8" r={R} strokeDasharray={AROUND} strokeDashoffset={AROUND * (1 - Math.min(Math.max(percent, 0), 100) / 100)} transform="rotate(-90 8 8)" />
  </svg>
);
