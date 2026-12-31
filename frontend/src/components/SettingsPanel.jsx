import { useEffect, useState } from "react";
import {
  changePassword,
  deleteAccount,
  exportAccountData,
  updateProfile,
} from "../authApi";

function StatusNote({ status }) {
  if (!status?.text) return null;
  const cls =
    status.type === "error"
      ? "border-rose-200 bg-rose-50 text-rose-800"
      : "border-emerald-200 bg-emerald-50 text-emerald-800";
  return (
    <div className={`rounded-xl border px-3 py-2 text-xs wrap-break-word ${cls}`}>
      {status.text}
    </div>
  );
}

export default function SettingsPanel({
  user,
  preferences,
  memoryCounts = {},
  onUserUpdated,
  onSavePreferences,
  onClearMemory,
  onAccountDeleted,
}) {
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileStatus, setProfileStatus] = useState(null);

  const [mode, setMode] = useState(preferences?.mode || "hybrid");
  const [engine, setEngine] = useState(preferences?.engine || "agent");
  const [topK, setTopK] = useState(preferences?.topK || 6);
  const [allowLivePubmed, setAllowLivePubmed] = useState(
    preferences?.allowLivePubmed ?? true
  );
  const [prefsStatus, setPrefsStatus] = useState(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwStatus, setPwStatus] = useState(null);

  const [exportBusy, setExportBusy] = useState(false);
  const [dataStatus, setDataStatus] = useState(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearBusy, setClearBusy] = useState(false);

  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deletePhrase, setDeletePhrase] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteStatus, setDeleteStatus] = useState(null);

  useEffect(() => {
    setFullName(user?.full_name || "");
  }, [user?.full_name]);

  useEffect(() => {
    setMode(preferences?.mode || "hybrid");
    setEngine(preferences?.engine || "agent");
    setTopK(preferences?.topK || 6);
    setAllowLivePubmed(preferences?.allowLivePubmed ?? true);
  }, [preferences]);

  async function handleProfileSave(e) {
    e.preventDefault();
    setProfileBusy(true);
    setProfileStatus(null);
    try {
      const updated = await updateProfile({ fullName: fullName.trim() });
      onUserUpdated?.(updated);
      setProfileStatus({ type: "success", text: "Profile updated." });
    } catch (err) {
      setProfileStatus({
        type: "error",
        text: err.message || "Could not update profile.",
      });
    } finally {
      setProfileBusy(false);
    }
  }

  function handlePrefsSave(e) {
    e.preventDefault();
    const nextPrefs = {
      mode,
      engine,
      topK: Number(topK),
      allowLivePubmed: Boolean(allowLivePubmed),
    };
    onSavePreferences?.(nextPrefs);
    setPrefsStatus({
      type: "success",
      text: "Defaults saved for this browser and applied immediately.",
    });
  }

  async function handlePasswordChange(e) {
    e.preventDefault();
    setPwStatus(null);
    if (newPassword.length < 8) {
      setPwStatus({
        type: "error",
        text: "New password must be at least 8 characters.",
      });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwStatus({
        type: "error",
        text: "New password and confirmation do not match.",
      });
      return;
    }
    setPwBusy(true);
    try {
      await changePassword({ currentPassword, newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPwStatus({ type: "success", text: "Password updated." });
    } catch (err) {
      setPwStatus({
        type: "error",
        text: err.message || "Could not change password.",
      });
    } finally {
      setPwBusy(false);
    }
  }

  async function handleExport() {
    setExportBusy(true);
    setDataStatus(null);
    try {
      const payload = await exportAccountData();
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const stamp = new Date().toISOString().slice(0, 10);
      link.href = url;
      link.download = `medgraph-export-${stamp}.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setDataStatus({ type: "success", text: "Export downloaded." });
    } catch (err) {
      setDataStatus({
        type: "error",
        text: err.message || "Export is unavailable until backend route is added.",
      });
    } finally {
      setExportBusy(false);
    }
  }

  async function handleConfirmClear() {
    setClearBusy(true);
    setDataStatus(null);
    try {
      await onClearMemory?.();
      setConfirmClear(false);
      setDataStatus({ type: "success", text: "Saved health memory cleared." });
    } catch (err) {
      setDataStatus({
        type: "error",
        text: err.message || "Could not clear health memory.",
      });
    } finally {
      setClearBusy(false);
    }
  }

  async function handleDeleteAccount(e) {
    e.preventDefault();
    setDeleteStatus(null);
    if (deletePhrase.trim() !== "DELETE") {
      setDeleteStatus({ type: "error", text: "Type DELETE to confirm." });
      return;
    }
    if (!deletePassword) {
      setDeleteStatus({ type: "error", text: "Enter your current password." });
      return;
    }
    setDeleteBusy(true);
    try {
      await deleteAccount({ password: deletePassword });
      onAccountDeleted?.();
    } catch (err) {
      setDeleteStatus({
        type: "error",
        text: err.message || "Could not delete account.",
      });
    } finally {
      setDeleteBusy(false);
    }
  }

  const createdLabel = user?.created_at
    ? new Date(user.created_at).toLocaleDateString()
    : "Unknown";

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-(--mg-border) bg-white p-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-bold text-(--mg-text)">Profile</h3>
          <p className="text-xs text-(--mg-text-muted)">
            Signed in since {createdLabel}. Email stays read-only for tenant isolation.
          </p>
        </div>

        <form onSubmit={handleProfileSave} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-(--mg-text)">
                Display name
              </label>
              <input
                type="text"
                maxLength={100}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Your name"
                className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-sm text-(--mg-text) outline-none focus:border-(--mg-primary)"
              />
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-(--mg-text)">
                Email
              </label>
              <input
                type="email"
                readOnly
                value={user?.email || ""}
                className="w-full rounded-xl border border-(--mg-border) bg-slate-50 px-3 py-2 text-sm text-(--mg-text-muted) outline-none"
              />
            </div>
          </div>

          <StatusNote status={profileStatus} />

          <button
            type="submit"
            disabled={profileBusy}
            className="rounded-xl bg-(--mg-primary) px-4 py-2 text-xs font-semibold text-white hover:opacity-95 disabled:opacity-60 cursor-pointer"
          >
            {profileBusy ? "Saving..." : "Save profile"}
          </button>
        </form>
      </section>

      <section className="rounded-2xl border border-(--mg-border) bg-white p-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-bold text-(--mg-text)">Research Defaults</h3>
          <p className="text-xs text-(--mg-text-muted)">
            Saved locally for this account. Applies to new queries automatically.
          </p>
        </div>

        <form onSubmit={handlePrefsSave} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-(--mg-text)">
                Retrieval mode
              </label>
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-xs font-medium text-(--mg-text) outline-none focus:border-(--mg-primary)"
              >
                <option value="hybrid">Hybrid (BM25 + Vector)</option>
                <option value="bm25">BM25 (Keyword)</option>
                <option value="vector">Vector (Semantic)</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-(--mg-text)">
                Default engine
              </label>
              <select
                value={engine}
                onChange={(e) => setEngine(e.target.value)}
                className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-xs font-medium text-(--mg-text) outline-none focus:border-(--mg-primary)"
              >
                <option value="agent">Agent (multi-step)</option>
                <option value="direct">Direct GraphRAG</option>
              </select>
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-(--mg-text)">
                Top-K papers ({topK})
              </label>
              <input
                type="range"
                min={3}
                max={12}
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="w-full accent-(--mg-primary) mt-2"
              />
            </div>
          </div>

          <label className="flex items-start gap-2.5 text-xs text-(--mg-text) cursor-pointer">
            <input
              type="checkbox"
              checked={allowLivePubmed}
              onChange={(e) => setAllowLivePubmed(e.target.checked)}
              className="mt-0.5 accent-(--mg-primary)"
            />
            <span>
              <span className="font-semibold">Allow live PubMed fallback</span>
              <span className="block text-(--mg-text-muted)">
                Uncheck to restrict Agent answers strictly to your local Neo4j graph corpus.
              </span>
            </span>
          </label>

          <StatusNote status={prefsStatus} />

          <button
            type="submit"
            className="rounded-xl bg-(--mg-primary) px-4 py-2 text-xs font-semibold text-white hover:opacity-95 cursor-pointer"
          >
            Save defaults
          </button>
        </form>
      </section>

      <section className="rounded-2xl border border-(--mg-border) bg-white p-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-bold text-(--mg-text)">Change Password</h3>
          <p className="text-xs text-(--mg-text-muted)">
            Passwords must be at least 8 characters and are hashed with Argon2id.
          </p>
        </div>

        <form onSubmit={handlePasswordChange} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input
              type="password"
              required
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Current password"
              className="rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-xs text-(--mg-text) outline-none focus:border-(--mg-primary)"
            />
            <input
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New password"
              className="rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-xs text-(--mg-text) outline-none focus:border-(--mg-primary)"
            />
            <input
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Confirm new password"
              className="rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-xs text-(--mg-text) outline-none focus:border-(--mg-primary)"
            />
          </div>

          <StatusNote status={pwStatus} />

          <button
            type="submit"
            disabled={pwBusy}
            className="rounded-xl border border-(--mg-border) bg-white px-4 py-2 text-xs font-semibold text-(--mg-text) hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
          >
            {pwBusy ? "Updating..." : "Update password"}
          </button>
        </form>
      </section>

      <section className="rounded-2xl border border-(--mg-border) bg-white p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="space-y-1">
            <h3 className="text-sm font-bold text-(--mg-text)">Data &amp; Privacy</h3>
            <p className="text-xs text-(--mg-text-muted)">
              Currently stored: {memoryCounts.facts ?? 0} fact(s),{" "}
              {memoryCounts.reports ?? 0} report(s), {memoryCounts.chats ?? 0} chat(s).
            </p>
          </div>
          <span className="rounded-full bg-(--mg-primary-soft) px-2.5 py-1 text-[11px] font-semibold text-(--mg-primary) w-fit">
            Fernet encrypted at rest
          </span>
        </div>

        <StatusNote status={dataStatus} />

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={exportBusy}
            onClick={handleExport}
            className="rounded-xl border border-(--mg-border) bg-white px-4 py-2 text-xs font-semibold text-(--mg-text) hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
          >
            {exportBusy ? "Exporting..." : "Export my data (JSON)"}
          </button>

          {!confirmClear ? (
            <button
              type="button"
              onClick={() => setConfirmClear(true)}
              className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-100 cursor-pointer"
            >
              Clear health memory
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-amber-900">
                Delete all saved facts &amp; reports?
              </span>
              <button
                type="button"
                disabled={clearBusy}
                onClick={handleConfirmClear}
                className="rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
              >
                {clearBusy ? "Clearing..." : "Confirm clear"}
              </button>
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="rounded-lg border border-(--mg-border) px-3 py-1.5 text-xs font-semibold text-(--mg-text-muted) cursor-pointer"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      </section>

      <section className="rounded-2xl border border-rose-200 bg-rose-50/50 p-5 space-y-3">
        <div className="space-y-1">
          <h3 className="text-sm font-bold text-rose-800">Delete Account</h3>
          <p className="text-xs text-rose-700">
            Permanently removes your account and wipes all chats, messages, health facts,
            uploaded reports, and check-ins. This cannot be undone.
          </p>
        </div>

        {!confirmDeleteOpen ? (
          <button
            type="button"
            onClick={() => setConfirmDeleteOpen(true)}
            className="rounded-xl border border-rose-300 bg-white px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 cursor-pointer"
          >
            Delete account...
          </button>
        ) : (
          <form onSubmit={handleDeleteAccount} className="space-y-3 pt-1">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="password"
                required
                autoComplete="current-password"
                value={deletePassword}
                onChange={(e) => setDeletePassword(e.target.value)}
                placeholder="Confirm current password"
                className="rounded-xl border border-rose-200 bg-white px-3 py-2 text-xs text-(--mg-text) outline-none focus:border-rose-500"
              />
              <input
                type="text"
                required
                value={deletePhrase}
                onChange={(e) => setDeletePhrase(e.target.value)}
                placeholder="Type DELETE to confirm"
                className="rounded-xl border border-rose-200 bg-white px-3 py-2 text-xs text-(--mg-text) outline-none focus:border-rose-500"
              />
            </div>

            <StatusNote status={deleteStatus} />

            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={deleteBusy}
                className="rounded-xl bg-rose-700 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-60 cursor-pointer"
              >
                {deleteBusy ? "Deleting..." : "Permanently delete"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setConfirmDeleteOpen(false);
                  setDeletePassword("");
                  setDeletePhrase("");
                  setDeleteStatus(null);
                }}
                className="rounded-xl border border-(--mg-border) bg-white px-4 py-2 text-xs font-semibold text-(--mg-text-muted) cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}