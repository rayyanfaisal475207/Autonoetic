import localFont from "next/font/local";

// Self-hosted (CSP font-src 'self'), Latin subsets of the variable fonts, OFL 1.1 (see
// ./fonts/OFL-*.txt). Size-adjusted fallbacks keep the layout from shifting while they load.
export const inter = localFont({
  src: "./fonts/inter-latin-wght.woff2",
  variable: "--font-inter",
  weight: "100 900",
  display: "swap",
  adjustFontFallback: "Arial",
});

export const sourceSerif = localFont({
  src: [
    { path: "./fonts/source-serif-4-latin-wght.woff2", style: "normal" },
    { path: "./fonts/source-serif-4-latin-wght-italic.woff2", style: "italic" },
  ],
  variable: "--font-source-serif",
  weight: "200 900",
  display: "swap",
  adjustFontFallback: "Times New Roman",
});

export const jetbrainsMono = localFont({
  src: "./fonts/jetbrains-mono-latin-wght.woff2",
  variable: "--font-jetbrains-mono",
  weight: "100 800",
  display: "swap",
  adjustFontFallback: false,
});
