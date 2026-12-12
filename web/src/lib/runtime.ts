import { useEffect, useState } from "react";
import { portalApi } from "./api";

export type PortalRuntimeMode = "local" | "edge";

export interface PortalRuntimeInfo {
  mode: PortalRuntimeMode;
  hostname: string;
  serviceName: string;
  label: string;
  storageNote: string;
  googleOAuthEnabled: boolean;
}

function guessInitialMode(): PortalRuntimeMode {
  if (typeof window === "undefined") return "edge";
  const h = window.location.hostname.toLowerCase();
  if (h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]") {
    return "local";
  }
  return "edge";
}

function buildInfo(
  mode: PortalRuntimeMode,
  serviceName?: string,
  googleOAuthEnabled?: boolean
): PortalRuntimeInfo {
  const hostname = typeof window !== "undefined" ? window.location.hostname : "twixi.deeeznuts.me";
  if (mode === "local") {
    return {
      mode: "local",
      hostname,
      serviceName: serviceName || "twixi-portal",
      label: "Local Loopback (127.0.0.1)",
      storageNote:
        "Sessions stay on loopback 127.0.0.1. Portal records live in ~/.local/share/twixi/portal.db, and supported secrets sync to ~/.config/twixi/config.json (0600).",
      googleOAuthEnabled: Boolean(googleOAuthEnabled),
    };
  }
  return {
    mode: "edge",
    hostname,
    serviceName: serviceName || "twixi-portal-edge",
    label: `Hosted Portal (${hostname} · Cloudflare D1)`,
    storageNote:
      "Your portal login, HttpOnly session cookie, and linked integration tokens (including Google OAuth) are stored in Cloudflare D1 for this hosted portal. Your Fedora MemoryOS database and voice audio stay on your local machine.",
    googleOAuthEnabled: googleOAuthEnabled ?? true,
  };
}

export function usePortalRuntime(): PortalRuntimeInfo {
  const [info, setInfo] = useState<PortalRuntimeInfo>(() => buildInfo(guessInitialMode()));

  useEffect(() => {
    let cancelled = false;
    portalApi
      .health()
      .then((res) => {
        if (cancelled) return;
        const detected: PortalRuntimeMode =
          res.service === "twixi-portal" ? "local" : "edge";
        setInfo(buildInfo(detected, res.service, res.google_oauth_enabled));
      })
      .catch(() => {
        // Keep hostname heuristic if health probe fails offline
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return info;
}
