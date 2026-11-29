import type { Level, PiiType } from "./api";

export const LEVEL_LABELS: Record<Level, string> = {
  public: "Public: fine to show anyone",
  internal: "Internal: your workspace only",
  confidential: "Confidential: personal or sensitive",
  restricted: "Restricted: never published",
};

export const LEVEL_SHORT: Record<Level, string> = {
  public: "Public",
  internal: "Internal",
  confidential: "Confidential",
  restricted: "Restricted",
};

export const PII_LABELS: Record<PiiType, string> = {
  name: "name",
  email: "email",
  phone: "phone number",
  national_id: "Emirates ID",
  passport: "passport number",
  iban: "IBAN",
  credit_card: "card number",
  address: "address",
  date_of_birth: "date of birth",
  ip_address: "IP address",
};

export const levelRank = (level: Level) =>
  (["public", "internal", "confidential", "restricted"] as Level[]).indexOf(level);

/** Short badge text for a detected personal-data column, or null. */
export function piiBadge(level: Level | undefined, pii: PiiType | null | undefined): string | null {
  if (!pii) return null;
  return `${level === "restricted" ? "Restricted" : "Personal data"}: ${PII_LABELS[pii]}`;
}

const PII_LEVEL: Record<PiiType, Level> = {
  national_id: "restricted",
  passport: "restricted",
  iban: "restricted",
  credit_card: "restricted",
  name: "confidential",
  email: "confidential",
  phone: "confidential",
  address: "confidential",
  date_of_birth: "confidential",
  ip_address: "confidential",
};

/** Same rule as the API (ADR 0015): changes that look less sensitive need a reason. */
export function needsReason(
  column: { detected_classification: Level; detected_pii_type: PiiType | null },
  level: Level,
  pii: PiiType | null,
): boolean {
  if (levelRank(level) < levelRank(column.detected_classification)) return true;
  if (column.detected_pii_type && pii !== column.detected_pii_type) return true;
  return !!pii && levelRank(level) < levelRank(PII_LEVEL[pii]);
}
