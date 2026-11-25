/** Full-page navigation to another site (Google's consent screen). A seam for tests. */
export function navigateTo(url: string): void {
  window.location.assign(url);
}
