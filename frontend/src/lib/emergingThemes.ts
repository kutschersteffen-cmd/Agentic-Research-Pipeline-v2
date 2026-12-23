// Emerging Themes wording and polling rules (spec showcase-themes-fixes, section 7).

export const SCHEDULE_SAVED = "Schedule saved.";

/** The schedule form's own check; null when the interval may be sent. NaN (an emptied field) counts as too small. */
export const intervalError = (hours: number): string | null => (hours >= 1 ? null : "Enter an interval of at least 1 hour.");
