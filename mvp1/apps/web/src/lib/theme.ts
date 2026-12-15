/** Light, dark or follow the system (redesign plan §4.4). Stored in this browser only. */
export type ThemeChoice = "light" | "dark" | "system";

export const THEME_STORAGE_KEY = "autonoetic-theme";

/**
 * Runs before the page paints (an inline script carrying the CSP nonce), so a stored choice
 * never flashes the other theme. "system" (or nothing stored) leaves data-theme unset.
 */
export const THEME_BOOT_SCRIPT = `try{var t=localStorage.getItem(${JSON.stringify(THEME_STORAGE_KEY)});if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}catch(e){}`;

export function readTheme(): ThemeChoice {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return stored === "light" || stored === "dark" ? stored : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(choice: ThemeChoice): void {
  const root = document.documentElement;
  try {
    if (choice === "system") window.localStorage.removeItem(THEME_STORAGE_KEY);
    else window.localStorage.setItem(THEME_STORAGE_KEY, choice);
  } catch {
    // storage blocked: the choice lasts for this page only
  }
  if (choice === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", choice);
}

const THEME_EVENT = "autonoetic-theme-change";

/** Tells every theme control on the page (account menu, Settings) that the choice changed. */
export function setTheme(choice: ThemeChoice): void {
  applyTheme(choice);
  window.dispatchEvent(new Event(THEME_EVENT));
}

/** For useSyncExternalStore: this tab's changes, and other tabs' through the storage event. */
export function subscribeTheme(onChange: () => void): () => void {
  window.addEventListener(THEME_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(THEME_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** The server can't know the choice: it renders "system" and the client corrects it. */
export const serverTheme = (): ThemeChoice => "system";
