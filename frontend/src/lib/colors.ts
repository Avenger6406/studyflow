/**
 * Course colours, in the order the server hands them out. Each light-mode hex maps
 * to a CSS variable that holds a lighter step in dark mode, so a course keeps its
 * identity in both themes. The order was checked for colour-blind separation
 * between neighbouring lanes; a colour the student picked themselves is used as is.
 */
export const COURSE_PALETTE = ['#02948c', '#da7134', '#7d5abc', '#669014', '#c95a8c', '#058ac2', '#c89509', '#8c3f91'];

export function courseColor(hex: string): string {
  const slot = COURSE_PALETTE.indexOf(hex.toLowerCase());
  return slot >= 0 ? `var(--course-${slot + 1})` : hex;
}
