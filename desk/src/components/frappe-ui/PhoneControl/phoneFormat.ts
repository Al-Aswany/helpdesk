/**
 * Pure phone formatting and parsing helpers for PhoneControl.
 *
 * Kept free of Vue imports so Desk unit tests can import and exercise them
 * directly under `node --test`.
 */

export interface CountryPhoneInfo {
  code: string;
  isd: string;
}

const SEPARATOR_RE = /[\s().-]+/g;

/** Strip spaces, hyphens, parentheses, and dots from an ISD prefix (e.g. "+ 345" -> "+345"). */
export function cleanIsd(isd: string | null | undefined): string {
  if (!isd) return "";
  const raw = String(isd).trim();
  if (!raw) return "";
  const stripped = raw.replace(SEPARATOR_RE, "");
  return stripped.startsWith("+")
    ? `+${stripped.slice(1).replace(/\+/g, "")}`
    : stripped.replace(/\+/g, "");
}

/**
 * Strip formatting separators (spaces, hyphens, parentheses, dots) while
 * preserving at most a single leading `+`.
 */
export function sanitizePhoneValue(value: string | null | undefined): string {
  if (!value) return "";
  const raw = String(value).trim();
  if (!raw) return "";
  const hasPlus = raw.startsWith("+");
  const stripped = raw.replace(SEPARATOR_RE, "");
  if (hasPlus) {
    return `+${stripped.replace(/\+/g, "")}`;
  }
  return stripped.replace(/\+/g, "");
}

/**
 * Parse a stored or pasted phone value into `{ country, localNumber }`.
 * Accepts both clean E.164 (`+201000000001`) and legacy dashed/spaced formats
 * (`+20-100 000-0001`).
 */
export function parsePhoneModel(
  value: unknown,
  countryCodes: Record<string, CountryPhoneInfo>
): { country: string | null; localNumber: string } {
  const raw =
    typeof value === "string"
      ? value.trim()
      : typeof value === "number"
      ? String(value)
      : "";
  if (!raw) {
    return { country: null, localNumber: "" };
  }

  // Form 1: "+ISD-NUMBER" (legacy dashed format)
  const dashIdx = raw.indexOf("-");
  if (dashIdx > 0) {
    const isdPart = cleanIsd(raw.substring(0, dashIdx));
    const numberPart = sanitizePhoneValue(raw.substring(dashIdx + 1)).replace(
      /^\+/,
      ""
    );
    const match = Object.entries(countryCodes).find(
      ([, info]) => cleanIsd(info.isd) === isdPart
    );
    if (match) {
      return { country: match[0], localNumber: numberPart };
    }
  }

  const cleaned = sanitizePhoneValue(raw);

  // Form 2: "+ISDNUMBER" (clean E.164 or spaced/parenthesized international)
  // Pick the longest matching ISD prefix so +1 (US) does not shadow +1242 (Bahamas).
  if (cleaned.startsWith("+")) {
    let bestName: string | null = null;
    let bestIsd = "";

    for (const [countryName, info] of Object.entries(countryCodes)) {
      const candidateIsd = cleanIsd(info.isd);
      if (
        candidateIsd &&
        cleaned.startsWith(candidateIsd) &&
        candidateIsd.length > bestIsd.length
      ) {
        bestName = countryName;
        bestIsd = candidateIsd;
      }
    }
    if (bestName) {
      return {
        country: bestName,
        localNumber: cleaned.substring(bestIsd.length),
      };
    }
  }

  return { country: null, localNumber: cleaned };
}

/**
 * Combine an ISD code and local input into clean international E.164 format
 * without dashes or spaces (e.g. `+201000000001`).
 * Never doubles the country code when the user pastes a full `+CC...` number.
 */
export function formatPhoneModel(
  isd: string | null | undefined,
  localNumber: string | null | undefined
): string {
  const cleanedLocal = sanitizePhoneValue(localNumber);
  if (!cleanedLocal) return "";
  if (cleanedLocal.startsWith("+")) {
    return cleanedLocal;
  }
  const normalizedIsd = cleanIsd(isd);
  return normalizedIsd ? `${normalizedIsd}${cleanedLocal}` : cleanedLocal;
}
