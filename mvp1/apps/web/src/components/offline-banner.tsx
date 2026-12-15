"use client";

import { WifiOff } from "lucide-react";
import { useSyncExternalStore } from "react";

function subscribe(callback: () => void): () => void {
  window.addEventListener("online", callback);
  window.addEventListener("offline", callback);
  return () => {
    window.removeEventListener("online", callback);
    window.removeEventListener("offline", callback);
  };
}

/** C01: an offline banner when the network drops. */
export function OfflineBanner() {
  const online = useSyncExternalStore(
    subscribe,
    () => navigator.onLine,
    () => true,
  );
  if (online) return null;
  return (
    <div
      role="status"
      className="sticky top-0 z-[55] flex items-center justify-center gap-2 bg-warning px-4 py-1.5 text-small font-medium text-background shadow-sm"
    >
      <WifiOff aria-hidden className="size-4" />
      You&apos;re offline. Changes can&apos;t be saved until the connection is back.
    </div>
  );
}
