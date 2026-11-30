import type { Health, User } from '../lib/types';
import { IconAnalyze, IconChat, IconClose, IconReports } from './Icons';

export type Tab = 'analyzer' | 'reports' | 'assistant';

interface HeaderProps {
  tab: Tab;
  onTabChange: (tab: Tab) => void;
  user: User | null;
  health: Health | null;
  onOpenAuth: () => void;
  onSignOut: () => void;
}

const TABS: { id: Tab; label: string; icon: typeof IconAnalyze }[] = [
  { id: 'analyzer', label: 'Analyzer', icon: IconAnalyze },
  { id: 'reports', label: 'Reports', icon: IconReports },
  { id: 'assistant', label: 'Ops Assistant', icon: IconChat },
];

export default function Header({
  tab,
  onTabChange,
  user,
  health,
  onOpenAuth,
  onSignOut,
}: HeaderProps) {
  const live = health?.llm_mode === 'live';
  const modeLabel = health ? (live ? 'Live · Gemini' : 'Mock Engine') : 'Connecting';

  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand__title">Work Report Analyzer</span>
        <span className="brand__label">Ops Workbench</span>
      </div>

      <nav className="tabs" role="tablist" aria-label="Workspace views">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={`tab${tab === id ? ' tab--active' : ''}`}
            onClick={() => onTabChange(id)}
          >
            <Icon />
            {label}
          </button>
        ))}
      </nav>

      <div className="topbar__right">
        <span
          className={`engine${live ? ' engine--live' : ''}`}
          title="Language model engine reported by /api/health"
        >
          <span className="engine__dot" aria-hidden="true" />
          {modeLabel}
        </span>

        {user ? (
          <div className="user-chip">
            <span className="user-chip__name">{user.name}</span>
            <span className="role-pill">{user.role}</span>
            <button
              type="button"
              className="icon-button"
              onClick={onSignOut}
              title="Sign out"
              aria-label="Sign out"
            >
              <IconClose size={14} />
            </button>
          </div>
        ) : (
          <button type="button" className="auth-button" onClick={onOpenAuth}>
            Sign in
          </button>
        )}
      </div>
    </header>
  );
}
