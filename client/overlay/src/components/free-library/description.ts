/** The module marks its rating lines with an invisible sign. The book page shows ratings next to the buttons, so here they are left out. */
export const withoutRatings = (html?: string | null) =>
  (html ?? '')
    .replace(/\u2063[^\n<]*(\n|<br\s*\/?>)?/g, '')
    .replace(/<p>\s*<\/p>/g, '')
    .trim()
