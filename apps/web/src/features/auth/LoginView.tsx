import { FormEvent, useState } from "react";
import { loginWithPassword } from "../../core/api/access";
import type { AppMessages } from "../../core/i18n/messages";
import type { AuthSessionResponse } from "../../core/types/access";
import { ACCESS_ERROR_CODES } from "../../core/enums";

interface LoginViewProps {
  text: AppMessages;
  onAuthenticated: (session: AuthSessionResponse) => void;
}

export function LoginView({ text, onAuthenticated }: LoginViewProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthError(null);
    setSubmitting(true);
    try {
      const result = await loginWithPassword(username, password);
      if (result.ok) {
        setPassword("");
        onAuthenticated(result.data);
      } else if (result.status === 429 || result.error?.code === ACCESS_ERROR_CODES.RATE_LIMITED) {
        setAuthError(text.rateLimited);
      } else {
        setAuthError(text.loginFailed);
      }
    } catch {
      setAuthError(text.loginFailed);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="auth-layout">
      <div>
        <h1>CEDAR</h1>
        <p>{text.description}</p>
      </div>
      <form className="auth-card" onSubmit={event => void handleSubmit(event)}>
        <h2>{text.signInTitle}</h2>
        <label className="field">
          <span>{text.username}</span>
          <input
            type="text"
            required
            autoComplete="username"
            value={username}
            onChange={event => setUsername(event.target.value)}
          />
        </label>
        <label className="field">
          <span>{text.password}</span>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={event => setPassword(event.target.value)}
          />
        </label>
        {authError && <p role="alert" className="auth-error">{authError}</p>}
        <button type="submit" className="primary-btn" disabled={submitting}>
          {submitting ? text.signingIn : text.signIn}
        </button>
      </form>
    </section>
  );
}
