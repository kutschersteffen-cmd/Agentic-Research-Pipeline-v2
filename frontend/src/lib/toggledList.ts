/** The list with `value` added, or removed when it is in it. */
export const toggledList = <T,>(list: T[], value: T): T[] => (list.includes(value) ? list.filter((x) => x !== value) : [...list, value]);
