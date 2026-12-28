import { useEffect, useRef } from "react";

/**
 * Runs `fill` once each time a form opens for `key`, and not again until it closes or opens for something else.
 * The page behind an open form refreshes on its own, and that must never wipe what someone has typed.
 */
export function useOnOpen(open: boolean, key: string, fill: () => void) {
  const filled = useRef<string | null>(null);
  useEffect(() => {
    if (!open) filled.current = null;
    else if (filled.current !== key) {
      filled.current = key;
      fill();
    }
  });
}
