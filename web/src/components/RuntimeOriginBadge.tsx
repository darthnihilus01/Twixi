import { Globe, HardDrive } from "lucide-react";
import { PortalRuntimeInfo } from "../lib/runtime";

export function RuntimeOriginBadge({ runtime }: { runtime: PortalRuntimeInfo }) {
  const isLocal = runtime.mode === "local";
  return (
    <span className={`origin-pill ${isLocal ? "origin-pill-local" : "origin-pill-edge"}`}>
      {isLocal ? <HardDrive size={14} aria-hidden="true" /> : <Globe size={14} aria-hidden="true" />}
      <span>{runtime.label}</span>
    </span>
  );
}
