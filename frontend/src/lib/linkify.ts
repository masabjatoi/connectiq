export interface TextPart {
  text: string;
  href?: string;
}

const LINK = /https?:\/\/[^\s<>"']+/g;

/** Split plain text into words and web links, so a link in a post can be clicked. Only http(s) links are made. */
export function linkify(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let at = 0;
  for (const m of text.matchAll(LINK)) {
    // Punctuation right after a link belongs to the sentence, not to the link.
    const href = m[0].replace(/[.,;:!?)\]]+$/, "");
    if (m.index > at) parts.push({ text: text.slice(at, m.index) });
    parts.push({ text: href, href });
    at = m.index + href.length;
  }
  if (at < text.length) parts.push({ text: text.slice(at) });
  return parts;
}
