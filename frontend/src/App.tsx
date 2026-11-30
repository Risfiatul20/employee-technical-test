import { useCallback, useEffect, useState } from 'react';
import Header from './components/Header';
import type { Tab } from './components/Header';
import AuthModal from './components/AuthModal';
import AnalyzerView from './views/AnalyzerView';
import ReportsView from './views/ReportsView';
import AssistantView from './views/AssistantView';
import { clearAuth, fetchHealth, fetchMe, getStoredUser } from './lib/api';
import type { Health, User } from './lib/types';

export default function App() {
  const [tab, setTab] = useState<Tab>('analyzer');
  const [user, setUser] = useState<User | null>(getStoredUser);
  const [health, setHealth] = useState<Health | null>(null);
  const [authOpen, setAuthOpen] = useState(false);
  const [inspectId, setInspectId] = useState<number | null>(null);
  const [version, setVersion] = useState(0);

  const refresh = useCallback(() => setVersion((current) => current + 1), []);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((data) => {
        if (active) setHealth(data);
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    return () => {
      active = false;
    };
  }, [version]);

  useEffect(() => {
    if (!getStoredUser()) return;
    let active = true;
    fetchMe()
      .then((fresh) => {
        if (active) setUser(fresh);
      })
      .catch(() => {
        if (!active) return;
        clearAuth();
        setUser(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleAuthenticated = (next: User) => {
    setUser(next);
    setAuthOpen(false);
    refresh();
  };

  const handleSignOut = () => {
    clearAuth();
    setUser(null);
    setInspectId(null);
    refresh();
  };

  const openReport = (reportId: number) => {
    setInspectId(reportId);
    setTab('reports');
  };

  return (
    <div className="app-shell">
      <Header
        tab={tab}
        onTabChange={setTab}
        user={user}
        health={health}
        onOpenAuth={() => setAuthOpen(true)}
        onSignOut={handleSignOut}
      />

      <main className="workspace">
        <div hidden={tab !== 'analyzer'}>
          <AnalyzerView onSaved={refresh} />
        </div>
        <div hidden={tab !== 'reports'}>
          <ReportsView
            user={user}
            version={version}
            inspectId={inspectId}
            onInspect={setInspectId}
            onCloseInspect={() => setInspectId(null)}
          />
        </div>
        <div hidden={tab !== 'assistant'}>
          <AssistantView user={user} onOpenReport={openReport} />
        </div>
      </main>

      <AuthModal
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthenticated={handleAuthenticated}
      />
    </div>
  );
}
