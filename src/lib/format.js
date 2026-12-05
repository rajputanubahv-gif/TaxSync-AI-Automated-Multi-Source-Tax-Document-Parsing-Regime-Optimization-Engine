// Indian grouping: 12,34,567
const inrFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export function inr(v) {
  if (v === null || v === undefined || v === "") return "–";
  const n = Number(v);
  return Number.isFinite(n) ? "₹" + inrFmt.format(Math.round(n)) : String(v);
}

export const DOC_NAMES = {
  form16: "Form 16",
  form26as: "Form 26AS",
  bank_statement: "Bank statement",
  other: "Not a tax document",
};

export const FIELD_NAMES = {
  EMPLOYER_NAME: "Employer",
  EMPLOYEE_NAME: "Employee name",
  DEDUCTOR_PAN: "Employer PAN",
  EMPLOYEE_PAN: "Your PAN",
  TAN: "Employer TAN",
  CERT_NO: "Certificate number",
  ASSESSMENT_YEAR: "Assessment year",
  PERIOD_FROM: "Period from",
  PERIOD_TO: "Period to",
  PAN: "PAN",
  ASSESSEE_NAME: "Name",
  FINANCIAL_YEAR: "Financial year",
  ACCOUNT_NAME: "Account holder",
  ACCOUNT_NO: "Account number",
  BRANCH: "Branch",
  STMT_FROM: "Statement from",
  STMT_TO: "Statement to",
  OPENING_BALANCE: "Opening balance",
};

export const LIMITS = { "80c": 150000, "80ccd_1b": 50000, "80d": 100000, "80d_parents": 100000,
  "80tta": 50000, "80e": 10000000, "80g": 10000000, professional_tax: 2500 };
