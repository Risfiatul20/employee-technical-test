import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { errorMessage, login, register } from '../lib/api';
import type { User } from '../lib/types';
import { IconClose } from './Icons';

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  onAuthenticated: (user: User) => void;
}

type Mode = 'login' | 'register';

const DEMO_ACCOUNTS = [
  { label: 'Demo admin', email: 'admin@halcom.local', password: 'Admin123!' },
  { label: 'Demo technician', email: 'tech@halcom.local', password: 'Tech123!' },
];

export default function AuthModal({ open, onClose, onAuthenticated }: AuthModalProps) {
  const [mode, setMode] = useState<Mode>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setBusy(false);
    const timer = window.setTimeout(() => emailRef.current?.focus(), 30);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user =
        mode === 'login' ? await login(email, password) : await register(name, email, password);
      onAuthenticated(user);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function useDemo(demoEmail: string, demoPassword: string) {
    setBusy(true);
    setError(null);
    try {
      onAuthenticated(await login(demoEmail, demoPassword));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="modal" role="dialog" aria-modal="true" aria-label="Account access">
        <div className="modal__head">
          <h2 className="modal__title">Account access</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close">
            <IconClose size={14} />
          </button>
        </div>

        <div className="modal__tabs" role="tablist" aria-label="Authentication mode">
          {(['login', 'register'] as Mode[]).map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={mode === item}
              className={`modal__tab${mode === item ? ' modal__tab--active' : ''}`}
              onClick={() => {
                setMode(item);
                setError(null);
              }}
            >
              {item === 'login' ? 'Sign in' : 'Register'}
            </button>
          ))}
        </div>

        <form className="modal__body" onSubmit={submit}>
          {mode === 'register' && (
            <label className="field">
              <span className="field__label">Name</span>
              <input
                className="input"
                value={name}
                onChange={(event) => setName(event.target.value)}
                autoComplete="name"
                required
              />
            </label>
          )}

          <label className="field">
            <span className="field__label">Email</span>
            <input
              ref={emailRef}
              className="input"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              required
            />
          </label>

          <label className="field">
            <span className="field__label">Password</span>
            <input
              className="input"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              minLength={6}
              required
            />
          </label>

          {error && (
            <div className="banner banner--error" role="alert">
              <span className="banner__body">{error}</span>
            </div>
          )}

          <button type="submit" className="btn btn--primary btn--block" disabled={busy}>
            {busy && <span className="spinner" aria-hidden="true" />}
            {mode === 'login' ? 'Sign in' : 'Create account'}
          </button>

          <div className="modal__divider">or use a demo account</div>

          <div className="demo-actions">
            {DEMO_ACCOUNTS.map((account) => (
              <button
                key={account.email}
                type="button"
                className="btn btn--sm btn--ghost"
                disabled={busy}
                onClick={() => void useDemo(account.email, account.password)}
              >
                {account.label}
              </button>
            ))}
          </div>

          <p className="modal__footnote">
            New accounts are created with the technician role. Demo accounts exist for
            evaluation only and should be disabled before a public deployment.
          </p>
        </form>
      </div>
    </div>
  );
}
