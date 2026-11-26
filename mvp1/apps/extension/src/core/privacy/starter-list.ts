/**
 * Starter private list (plan module M08, decision D17; project spec §6.4).
 *
 * Deterministic categories of sensitive sites that are private from the first moment, even if
 * the user never opens settings. No AI classification is used: only host names, well-known
 * domains and sign-in paths. The user can turn a category off, or exempt one site (M12, M14).
 * The privacy engine applies a match as a private site rule (precedence step 3).
 */

export const STARTER_CATEGORIES = [
  'banking_payments',
  'health',
  'government_id',
  'webmail',
  'sign_in',
  'local_network',
] as const;
export type StarterCategory = (typeof STARTER_CATEGORIES)[number];

export const STARTER_CATEGORY_LABELS: Record<StarterCategory, string> = {
  banking_payments: 'Banking and payments',
  health: 'Health and medical',
  government_id: 'Government and ID services',
  webmail: 'Webmail',
  sign_in: 'Sign-in and account pages',
  local_network: 'Local network (localhost, home and office devices)',
};

interface CategoryRules {
  /** A host label containing one of these words (e.g. "bank" in "mybank.example"). */
  hostWords?: string[];
  /** Exact registrable domains or hosts (and their subdomains). */
  domains?: string[];
  /** Host starts with one of these labels (e.g. "mail." in "mail.example.com"). */
  hostPrefixes?: string[];
  /** Host ends with one of these suffixes (e.g. ".gov"). */
  hostSuffixes?: string[];
  /** Path segment that marks the page (e.g. "/login"). */
  pathSegments?: string[];
}

const RULES: Record<StarterCategory, CategoryRules> = {
  banking_payments: {
    hostWords: ['bank', 'banking', 'paypal', 'payoneer', 'creditcard'],
    domains: [
      'paypal.com', 'stripe.com', 'wise.com', 'revolut.com', 'payoneer.com', 'skrill.com',
      'americanexpress.com', 'visa.com', 'mastercard.com', 'jazzcash.com.pk', 'easypaisa.com.pk',
      'sadapay.pk', 'nayapay.com', 'binance.com', 'coinbase.com',
    ],
  },
  health: {
    hostWords: ['health', 'clinic', 'hospital', 'pharmacy', 'medical', 'patient', 'doctor'],
    domains: ['webmd.com', 'mayoclinic.org', 'nhs.uk', 'healthline.com', 'marham.pk', 'oladoc.com', 'sehat.com.pk'],
  },
  government_id: {
    hostSuffixes: ['.gov', '.gov.pk', '.gov.uk', '.gov.in', '.gc.ca', '.gov.au', '.mil', '.go.jp', '.gouv.fr', '.europa.eu'],
    domains: ['nadra.gov.pk', 'id.me', 'login.gov'],
  },
  webmail: {
    hostPrefixes: ['mail.', 'webmail.', 'email.', 'inbox.'],
    domains: ['outlook.live.com', 'outlook.office.com', 'outlook.office365.com', 'mail.google.com', 'mail.yahoo.com', 'proton.me', 'tutanota.com', 'zoho.com'],
  },
  sign_in: {
    hostPrefixes: ['login.', 'signin.', 'auth.', 'sso.', 'accounts.', 'account.', 'id.', 'secure.'],
    domains: ['accounts.google.com', 'login.microsoftonline.com', 'login.live.com', 'appleid.apple.com', 'auth0.com', 'okta.com'],
    pathSegments: ['/login', '/signin', '/sign-in', '/log-in', '/logon', '/auth', '/oauth', '/sso', '/password', '/2fa', '/mfa', '/verify'],
  },
  local_network: {
    hostSuffixes: ['.localhost', '.local', '.internal', '.lan', '.home.arpa'],
    domains: ['localhost'],
  },
};

export interface StarterPage {
  /** Lower-case host without port. */
  host: string;
  /** Path, e.g. "/login.html". */
  path: string;
}

function matchesDomain(host: string, domain: string): boolean {
  return host === domain || host.endsWith(`.${domain}`);
}

function isPrivateIp(host: string): boolean {
  const bare = host.replace(/^\[|\]$/g, '');
  if (bare === '::1' || bare.startsWith('fe80:') || bare.startsWith('fc') || bare.startsWith('fd')) return true;
  const parts = bare.split('.').map(Number);
  if (parts.length !== 4 || parts.some((p) => !Number.isInteger(p) || p < 0 || p > 255)) return false;
  const [a, b] = parts as [number, number, number, number];
  return a === 10 || a === 127 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254) || a === 0;
}

function pathHasSegment(path: string, segment: string): boolean {
  const lower = path.toLowerCase();
  const at = lower.indexOf(segment);
  if (at === -1) return false;
  const next = lower.charAt(at + segment.length);
  // "/login", "/login/", "/login.html", "/login?x" match; "/logins-history" does not.
  return next === '' || next === '/' || next === '.' || next === '-' || next === '_';
}

export function matchCategory(category: StarterCategory, page: StarterPage): boolean {
  const host = page.host.toLowerCase();
  const rules = RULES[category];
  if (category === 'local_network' && isPrivateIp(host)) return true;
  if (rules.domains?.some((d) => matchesDomain(host, d))) return true;
  if (rules.hostPrefixes?.some((p) => host.startsWith(p))) return true;
  if (rules.hostSuffixes?.some((s) => host.endsWith(s))) return true;
  if (rules.hostWords?.some((w) => host.split('.').some((label) => label.includes(w)))) return true;
  if (rules.pathSegments?.some((s) => pathHasSegment(page.path, s))) return true;
  return false;
}

/** The first enabled starter category that covers the page, or null. */
export function matchStarterList(page: StarterPage, enabled: readonly StarterCategory[]): StarterCategory | null {
  for (const category of STARTER_CATEGORIES) {
    if (enabled.includes(category) && matchCategory(category, page)) return category;
  }
  return null;
}
