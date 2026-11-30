import { useCallback, useEffect, useState } from 'react';
import {
  errorMessage,
  fetchAdminOverview,
  getReport,
  listReports,
  removeReport,
} from '../lib/api';
import type { AdminOverview, Report, ReportList, User } from '../lib/types';
import { IconClose, IconSearch, IconTrash } from '../components/Icons';

interface ReportsViewProps {
  user: User | null;
  version: number;
  inspectId: number | null;
  onInspect: (reportId: number) => void;
  onCloseInspect: () => void;
}

const CHIPS: { key: keyof Pick<Report, 'completed' | 'in_progress' | 'pending' | 'blockers'>; short: string; label: string }[] = [
  { key: 'completed', short: 'C', label: 'Completed' },
  { key: 'in_progress', short: 'IP', label: 'In progress' },
  { key: 'pending', short: 'P', label: 'Pending' },
  { key: 'blockers', short: 'B', label: 'Blockers' },
];

const SECTIONS: { key: 'completed' | 'in_progress' | 'pending' | 'blockers'; label: string }[] = [
  { key: 'completed', label: 'Completed' },
  { key: 'in_progress', label: 'In progress' },
  { key: 'pending', label: 'Pending' },
  { key: 'blockers', label: 'Blockers' },
];

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date);
}

function ownerLabel(report: Report): string {
  if (report.owner_email) return report.owner_email;
  return report.is_seed ? 'Baseline seed' : 'Guest session';
}

export default function ReportsView({
  user,
  version,
  inspectId,
  onInspect,
  onCloseInspect,
}: ReportsViewProps) {
  const [data, setData] = useState<ReportList | null>(null);
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [blockersOnly, setBlockersOnly] = useState(false);
  const [detail, setDetail] = useState<Report | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [confirmId, setConfirmId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [reports, adminData] = await Promise.all([
        listReports(),
        user?.role === 'admin' ? fetchAdminOverview().catch(() => null) : Promise.resolve(null),
      ]);
      setData(reports);
      setOverview(adminData);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    void load();
  }, [load, version]);

  useEffect(() => {
    if (inspectId == null) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailLoading(true);
    getReport(inspectId)
      .then((report) => {
        if (active) setDetail(report);
      })
      .catch((err) => {
        if (active) setError(errorMessage(err));
      })
      .finally(() => {
        if (active) setDetailLoading(false);
      });
    return () => {
      active = false;
    };
  }, [inspectId]);

  useEffect(() => {
    if (!detail) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseInspect();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [detail, onCloseInspect]);

  async function handleDelete(id: number) {
    if (confirmId !== id) {
      setConfirmId(id);
      window.setTimeout(() => {
        setConfirmId((current) => (current === id ? null : current));
      }, 4000);
      return;
    }
    setBusyId(id);
    setError(null);
    try {
      await removeReport(id);
      setConfirmId(null);
      if (id === inspectId) onCloseInspect();
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  const reports = data?.reports ?? [];
  const needle = query.trim().toLowerCase();
  const filtered = reports.filter((report) => {
    if (blockersOnly && report.blockers.length === 0) return false;
    if (!needle) return true;
    const haystack = [
      report.project ?? '',
      report.owner_email ?? '',
      ...report.completed,
      ...report.in_progress,
      ...report.pending,
      ...report.blockers,
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(needle);
  });

  const summary = data?.summary;

  return (
    <>
      <div className="kpis">
        <div className="kpi">
          <span className="kpi__value">{summary?.total_reports ?? 0}</span>
          <span className="kpi__label">Total reports</span>
        </div>
        <div className="kpi">
          <span className="kpi__value">{summary?.total_blockers ?? 0}</span>
          <span className="kpi__label">Active blockers</span>
        </div>
        <div className="kpi">
          <span className="kpi__value">
            {Math.round((summary?.completion_rate ?? 0) * 100)}%
          </span>
          <span className="kpi__label">Avg completion rate</span>
        </div>
      </div>

      {error && (
        <div className="banner banner--error banner--spaced" role="alert">
          <span className="banner__body">{error}</span>
          <button type="button" className="btn btn--sm" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      {overview && overview.blockers_by_project.length > 0 && (
        <section className="panel hotspot">
          <div className="panel__head">
            <h2 className="panel__title">Blocker hotspots</h2>
            <span className="scope-chip">Admin global scope</span>
          </div>
          <div className="hotspot__list">
            {overview.blockers_by_project.map((group) => (
              <div key={group.project} className="hotspot__item">
                <span className="hotspot__project">{group.project}</span>
                <div className="hotspot__blockers">
                  {group.blockers.map((blocker) => (
                    <span key={blocker}>— {blocker}</span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="panel section-gap">
        <div className="panel__head">
          <h2 className="panel__title">Report history</h2>
          <span className="scope-chip">
            {data?.scope === 'admin'
              ? 'Global · admin'
              : data?.scope === 'technician'
                ? 'Own + baseline'
                : 'Session + baseline'}
          </span>
        </div>

        <div className="filters">
          <div className="search">
            <IconSearch />
            <input
              type="search"
              value={query}
              placeholder="Search project, task or owner"
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search reports"
            />
          </div>
          <button
            type="button"
            className={`toggle${blockersOnly ? ' toggle--active' : ''}`}
            aria-pressed={blockersOnly}
            onClick={() => setBlockersOnly((current) => !current)}
          >
            <span className="toggle__box" aria-hidden="true">
              ✓
            </span>
            Blockers only
          </button>
        </div>

        {loading ? (
          <div className="empty-state">
            <span className="empty-state__text">Loading reports…</span>
          </div>
        ) : filtered.length === 0 ? (
          <div className="empty-state">
            <h3 className="empty-state__title">No reports match</h3>
            <p className="empty-state__text">
              Analyze a report first, or clear the search and blocker filter.
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Project</th>
                  <th scope="col">Source</th>
                  <th scope="col">Status</th>
                  <th scope="col">Created</th>
                  <th scope="col">Owner</th>
                  <th scope="col" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {filtered.map((report) => (
                  <tr key={report.id}>
                    <td>
                      {report.project ? (
                        <span className="cell-project">{report.project}</span>
                      ) : (
                        <span className="cell-project cell-project--empty">Unspecified</span>
                      )}
                    </td>
                    <td>
                      <span className="source-chip">{report.source_type}</span>
                    </td>
                    <td>
                      <div className="chips">
                        {CHIPS.map(({ key, short, label }) => (
                          <span key={key} className={`chip chip--${key}`} title={label}>
                            {short} {report[key].length}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <span className="cell-time">{formatTime(report.created_at)}</span>
                    </td>
                    <td className="muted">{ownerLabel(report)}</td>
                    <td>
                      <div className="row-actions">
                        <button
                          type="button"
                          className="btn btn--quiet btn--sm"
                          onClick={() => {
                            if (inspectId === report.id) onCloseInspect();
                            else onInspect(report.id);
                          }}
                        >
                          Inspect
                        </button>
                        {confirmId === report.id && <span className="confirm-text">Confirm?</span>}
                        <button
                          type="button"
                          className="icon-button icon-button--danger"
                          onClick={() => void handleDelete(report.id)}
                          disabled={!report.can_delete || busyId === report.id}
                          title={
                            report.can_delete
                              ? 'Delete report'
                              : 'Not permitted for your role or ownership'
                          }
                          aria-label={`Delete report ${report.id}`}
                        >
                          {busyId === report.id ? <span className="spinner" /> : <IconTrash />}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {detail && (
        <>
          <div className="drawer-backdrop" onClick={onCloseInspect} role="presentation" />
          <aside className="drawer" role="dialog" aria-modal="true" aria-label="Report detail">
            <div className="drawer__head">
              <div className="drawer__title">
                <span className="project-badge">{detail.project ?? 'Unspecified'}</span>
                <span className="drawer__subtitle">
                  Report #{detail.id} · {formatTime(detail.created_at)}
                </span>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={onCloseInspect}
                aria-label="Close detail"
              >
                <IconClose />
              </button>
            </div>

            <div className="drawer__body">
              {detailLoading && <span className="muted">Loading…</span>}

              <section>
                <h3 className="drawer__section-title">Attributes</h3>
                <dl className="drawer__meta">
                  <dt>Source</dt>
                  <dd>{detail.source_type === 'pdf' ? detail.source_filename ?? 'PDF' : 'Text input'}</dd>
                  <dt>Owner</dt>
                  <dd>{ownerLabel(detail)}</dd>
                  <dt>Engine</dt>
                  <dd className="mono">{detail.llm_mode}</dd>
                  <dt>Report ID</dt>
                  <dd className="mono">#{detail.id}</dd>
                </dl>
              </section>

              {SECTIONS.map(({ key, label }) => (
                <section key={key}>
                  <h3 className="drawer__section-title">
                    {label} · {detail[key].length}
                  </h3>
                  {detail[key].length ? (
                    <div className="drawer__blocker-list">
                      {detail[key].map((item) => (
                        <span key={item}>— {item}</span>
                      ))}
                    </div>
                  ) : (
                    <span className="muted small-text">None reported</span>
                  )}
                </section>
              ))}

              {detail.report_text && (
                <section>
                  <h3 className="drawer__section-title">Source text</h3>
                  <pre className="drawer__text">{detail.report_text}</pre>
                </section>
              )}
            </div>
          </aside>
        </>
      )}
    </>
  );
}
