import { useState } from "react";
import { loginUser, registerUser } from "../authApi";

export default function AuthScreen({
  onAuthenticated,
  initialMode = "login",
  modal = false,
  onClose,
}) {
  const [mode, setMode] = useState(initialMode);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const isRegister = mode === "register";

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    if (isRegister && password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setSubmitting(true);
    try {
      const user = isRegister
        ? await registerUser({ email, password, fullName })
        : await loginUser({ email, password });
      onAuthenticated?.(user);
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  function switchMode(nextMode) {
    setMode(nextMode);
    setError("");
  }

  const card = (
    <div
      className={`relative w-full max-w-md rounded-2xl border border-(--mg-border) bg-white p-7 space-y-6 ${
        modal ? "shadow-xl" : "shadow-sm"
      }`}
    >
      {modal && onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Close sign in modal"
          className="absolute right-4 top-4 inline-flex h-8 w-8 items-center justify-center rounded-lg text-sm text-(--mg-text-muted) hover:bg-slate-100 hover:text-(--mg-text) transition-colors cursor-pointer"
        >
          ✕
        </button>
      )}

      <div className="text-center space-y-2">
        <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-(--mg-primary) text-white font-extrabold text-base shadow-sm">
          MG
        </div>
        <h2 className="text-xl font-extrabold tracking-tight text-(--mg-text)">
          {isRegister ? "Create your MedGraph account" : "Sign in to MedGraph"}
        </h2>
        <p className="text-xs text-(--mg-text-muted)">
          Your chats, uploaded lab reports, and health memory stay isolated and encrypted.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-1 rounded-xl border border-(--mg-border) bg-slate-50 p-1 text-xs font-semibold">
        <button
          type="button"
          onClick={() => switchMode("login")}
          className={`rounded-lg py-1.5 transition-colors cursor-pointer ${
            !isRegister
              ? "bg-white text-(--mg-text) shadow-sm"
              : "text-(--mg-text-muted) hover:text-(--mg-text)"
          }`}
        >
          Sign in
        </button>
        <button
          type="button"
          onClick={() => switchMode("register")}
          className={`rounded-lg py-1.5 transition-colors cursor-pointer ${
            isRegister
              ? "bg-white text-(--mg-text) shadow-sm"
              : "text-(--mg-text-muted) hover:text-(--mg-text)"
          }`}
        >
          Create account
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        {isRegister && (
          <div className="space-y-1">
            <label className="block text-xs font-semibold text-(--mg-text)">
              Name (optional)
            </label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              maxLength={100}
              placeholder="Your name"
              className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-sm text-(--mg-text) outline-none focus:border-(--mg-primary)"
            />
          </div>
        )}

        <div className="space-y-1">
          <label className="block text-xs font-semibold text-(--mg-text)">
            Email
          </label>
          <input
            type="email"
            required
            autoComplete="email"
            autoFocus={modal}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-sm text-(--mg-text) outline-none focus:border-(--mg-primary)"
          />
        </div>

        <div className="space-y-1">
          <label className="block text-xs font-semibold text-(--mg-text)">
            Password
          </label>
          <input
            type="password"
            required
            minLength={isRegister ? 8 : 1}
            autoComplete={isRegister ? "new-password" : "current-password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={isRegister ? "At least 8 characters" : "Enter password"}
            className="w-full rounded-xl border border-(--mg-border) bg-white px-3 py-2 text-sm text-(--mg-text) outline-none focus:border-(--mg-primary)"
          />
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-xl bg-(--mg-primary) py-2.5 text-sm font-semibold text-white hover:opacity-95 disabled:opacity-60 transition-opacity cursor-pointer"
        >
          {submitting
            ? isRegister
              ? "Creating account..."
              : "Signing in..."
            : isRegister
            ? "Create account"
            : "Sign in"}
        </button>
      </form>
    </div>
  );

  if (modal) {
    return card;
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-10 bg-slate-50">
      {card}
    </div>
  );
}