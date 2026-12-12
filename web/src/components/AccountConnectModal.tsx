import { useEffect, useState } from "react";
import { ShieldCheck, X } from "lucide-react";
import { AccountItem } from "../lib/api";

interface Props {
  account: AccountItem | null;
  saving: boolean;
  onClose: () => void;
  onSave: (provider: string, data: Record<string, unknown>) => Promise<void>;
}

export function AccountConnectModal({ account, saving, onClose, onSave }: Props) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState("");

  useEffect(() => {
    if (!account) return;
    const initial: Record<string, string> = {};
    for (const f of account.fields) {
      if (f.secret) {
        initial[f.name] = "";
      } else {
        const metaVal = account.metadata?.[f.name];
        initial[f.name] =
          metaVal !== undefined && metaVal !== null
            ? String(metaVal)
            : f.default !== undefined
              ? String(f.default)
              : "";
      }
    }
    setValues(initial);
    setError("");
  }, [account]);

  useEffect(() => {
    if (!account) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [account, onClose]);

  if (!account) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await onSave(account.provider, values);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save connection.");
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="connect-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-panel">
        <div className="account-card-head">
          <div>
            <h2 id="connect-modal-title" className="section-h3">
              {account.configured ? `Configure ${account.name}` : `Connect ${account.name}`}
            </h2>
            <p className="body-copy" style={{ marginTop: 4 }}>
              {account.summary}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            aria-label="Close dialog"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </div>

        <div
          style={{
            backgroundColor: "var(--bg-canvas)",
            border: "1px solid var(--border-hairline)",
            borderRadius: "var(--radius-md)",
            padding: 14,
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              fontWeight: 600,
              fontSize: "0.875rem",
              marginBottom: 8,
            }}
          >
            <ShieldCheck size={16} aria-hidden="true" />
            <span>Permissions requested by Twixi</span>
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, color: "var(--ink-muted)", fontSize: "0.9rem" }}>
            {account.permissions.map((perm) => (
              <li key={perm} style={{ marginBottom: 4 }}>
                {perm}
              </li>
            ))}
          </ul>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {account.fields.map((field) => (
            <div key={field.name} className="form-field">
              <label className="form-label" htmlFor={`field-${field.name}`}>
                {field.label}
                {field.secret && account.secret_hint
                  ? ` (saved: ${account.secret_hint}; leave blank to keep)`
                  : ""}
              </label>
              <input
                id={`field-${field.name}`}
                className="form-input"
                type={field.type}
                placeholder={field.placeholder || ""}
                required={Boolean(field.required && !(field.secret && account.secret_hint))}
                value={values[field.name] ?? ""}
                onChange={(e) =>
                  setValues((prev) => ({
                    ...prev,
                    [field.name]: e.target.value,
                  }))
                }
              />
            </div>
          ))}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 6 }}>
            <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : account.configured ? "Save changes" : "Link account"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
