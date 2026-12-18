/**
 * Locate a source snippet inside a PDF page's text items so the viewer can highlight it.
 *
 * PDF text comes as many small items with their own spacing and hyphenation, and the snippet
 * may contain Markdown table pipes or a trailing ellipsis. Both sides are reduced to lower-case
 * letters and digits before matching, and the match is mapped back to per-item character ranges.
 */

export type ItemRanges = Map<number, [number, number]>;

const KEEP = /[\p{L}\p{N}]/u;
const MIN_MATCH = 16;

interface NormalisedPage {
  text: string;
  positions: Array<[number, number]>;
}

function normalisePage(items: readonly string[]): NormalisedPage {
  let text = "";
  const positions: Array<[number, number]> = [];
  items.forEach((item, itemIndex) => {
    for (let offset = 0; offset < item.length; offset += 1) {
      const char = item[offset];
      if (KEEP.test(char)) {
        text += char.toLowerCase();
        positions.push([itemIndex, offset]);
      }
    }
  });
  return { text, positions };
}

function normalise(text: string): string {
  return [...text.toLowerCase()].filter((char) => KEEP.test(char)).join("");
}

/** The whole snippet, else its start or end: whichever is found first on the page. */
function candidates(snippet: string): string[] {
  const full = normalise(snippet.replace(/…$/, ""));
  return [full, full.slice(0, 120), full.slice(-120), full.slice(0, 60), full.slice(-60)].filter(
    (candidate) => candidate.length >= MIN_MATCH,
  );
}

export function findSnippetRanges(items: readonly string[], snippet: string): ItemRanges {
  const page = normalisePage(items);
  const ranges: ItemRanges = new Map();
  for (const candidate of candidates(snippet)) {
    const start = page.text.indexOf(candidate);
    if (start === -1) continue;
    for (const [itemIndex, offset] of page.positions.slice(start, start + candidate.length)) {
      const current = ranges.get(itemIndex);
      ranges.set(itemIndex, current ? [current[0], offset + 1] : [offset, offset + 1]);
    }
    break;
  }
  return ranges;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
}

/** HTML for one text item with its matched range wrapped in <mark>. */
export function highlightItem(text: string, range: [number, number] | undefined): string {
  if (!range) return escapeHtml(text);
  const [start, end] = range;
  return (
    escapeHtml(text.slice(0, start)) +
    `<mark class="pdf-highlight">${escapeHtml(text.slice(start, end))}</mark>` +
    escapeHtml(text.slice(end))
  );
}
