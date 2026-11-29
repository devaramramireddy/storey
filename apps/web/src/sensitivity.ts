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
