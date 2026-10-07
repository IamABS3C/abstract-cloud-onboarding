// A check over a list proves nothing when the list is empty: "all 0 zips download" is a PASS line
// that tested no zip. Every e2e check that loops over items also requires at least one item.

/** True when every count is a whole number of at least one. No counts at all is false. */
export const nonEmpty = (...counts: number[]): boolean => counts.length > 0 && counts.every((c) => Number.isInteger(c) && c >= 1);
