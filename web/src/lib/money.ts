/**
 * Money is integer tyiyn (1 som = 100 tyiyn) everywhere, never a float (spec rule).
 * The browser only turns what a person types ("1 500,50") into tyiyn by reading the
 * digits as text; every amount on screen comes from the server's `*_display` fields.
 */

/** 100 million som: the server's upper bound (MAX_PRICE_TYIYN). */
export const MAX_TYIYN = 10_000_000_000;

const AMOUNT = /^(\d{1,9})(?:[.,](\d{1,2}))?$/;

/**
 * "1500" -> 150000, "1 500,5" -> 150050, "0.05" -> 5. Spaces (also non-breaking) are
 * thousands separators. Negative numbers, more than 2 decimals or anything else -> null.
 */
export function parseSomToTyiyn(input: string): number | null {
  const text = input.replace(/[\s  ]/g, "");
  const match = AMOUNT.exec(text);
  if (!match) return null;
  const whole = Number.parseInt(match[1], 10);
  const fraction = Number.parseInt((match[2] ?? "").padEnd(2, "0"), 10);
  const tyiyn = whole * 100 + fraction;
  return tyiyn <= MAX_TYIYN ? tyiyn : null;
}

/** 150050 -> "1500.50" for pre-filling an input (a new estimate version). */
export function tyiynToInput(tyiyn: number): string {
  const whole = Math.trunc(tyiyn / 100);
  const fraction = String(tyiyn % 100).padStart(2, "0");
  return fraction === "00" ? String(whole) : `${whole}.${fraction}`;
}
