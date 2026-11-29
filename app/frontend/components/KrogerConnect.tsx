"use client";

import { useCallback, useEffect, useState } from "react";
import { disconnectKroger, getKrogerStatus, krogerLoginUrl } from "@/lib/api";
import type { KrogerStatus } from "@/lib/types";

/** Whether this server can add to your Kroger cart, with a Connect Kroger button. Sign-in opens in a new tab;
 *  the server keeps the tokens, so this page only ever learns "connected" or not. */
export default function KrogerConnect() {
  const [status, setStatus] = useState<KrogerStatus | null | undefined>(undefined);
  const refresh = useCallback(() => {
    getKrogerStatus().then(setStatus);
  }, []);

  // Check now, and again whenever you come back from the Kroger sign-in tab.
  useEffect(() => {
    refresh();
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [refresh]);

  if (status === undefined) return <p className="fine">Checking your Kroger connection…</p>;
  if (status === null) return <p className="fine">Can&apos;t reach the MealCart server to check Kroger.</p>;
  if (!status.configured) {
    return <p className="fine">Kroger isn&apos;t set up on this server. Add the KROGER_ settings to app/.env and restart it.</p>;
  }
  if (status.connected) {
    return (
      <p className="fine">
        ✓ Kroger connected · {status.modality.toLowerCase()}{" "}
        <button type="button" className="btn btn-link" onClick={() => disconnectKroger().then(refresh)}>Disconnect</button>
      </p>
    );
  }
  return (
    <div className="row">
      <a className="btn btn-quiet" href={krogerLoginUrl} target="_blank" rel="noreferrer">Connect Kroger</a>
      <span className="fine">Opens kroger.com in a new tab. MealCart always asks before adding to your cart.</span>
    </div>
  );
}
