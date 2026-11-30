import { useRef, useState } from 'react';
import type { DragEvent, KeyboardEvent } from 'react';
import { analyzePdf, analyzeReport, errorMessage, extractPdf } from '../lib/api';
import type { Analysis, StatusKey } from '../lib/types';
import { IconAlert, IconCheck, IconCopy, IconUpload } from '../components/Icons';

const MAX_CHARS = 25_000;

const PRESETS = [
  {
    label: 'CIT-30 (Brief Sample)',
    text: 'Project: CIT-30\nTechnician Work Report\nPada hari ini teknisi telah menyelesaikan instalasi access point di lokasi pelanggan. Konfigurasi VLAN masih dalam proses pengerjaan. Pengujian koneksi jaringan belum dilakukan karena akses ke switch utama belum diberikan oleh tim terkait. Dokumentasi pekerjaan juga belum dibuat.',
  },
  {
    label: 'Critical Blockers',
    text: 'Project: OPS-22\nSOW: OPS-22-003\nPenggantian dua unit switch akses telah selesai dikerjakan. Konfigurasi ulang trunk port masih dalam proses pengerjaan. Pengujian redundansi link belum dilakukan karena menunggu jadwal pemadaman dari tim gedung. Backup konfigurasi perangkat belum dibuat karena akses ke server TFTP belum diberikan.',
  },
  {
    label: 'No Project ID',
    text: 'Hari ini teknisi menyelesaikan penggantian kabel UTP di ruang server. Pengujian koneksi belum dilakukan karena menunggu persetujuan perubahan dari tim jaringan. Dokumentasi pekerjaan juga belum dibuat.',
  },
];

const STATUS: { key: StatusKey; label: string }[] = [
  { key: 'completed', label: 'Completed' },
  { key: 'in_progress', label: 'In Progress' },
  { key: 'pending', label: 'Pending' },
  { key: 'blockers', label: 'Blockers' },
];

function buildSummary(analysis: Analysis): string {
  const lines = [`${analysis.project ?? 'Unspecified'} — Work report summary`, ''];
  for (const { key, label } of STATUS) {
    const items = analysis[key];
    lines.push(`${label} (${items.length})`);
    lines.push(...(items.length ? items.map((item) => `• ${item}`) : ['• None reported']));
    lines.push('');
  }
  return lines.join('\n').trim();
}

export default function AnalyzerView({ onSaved }: { onSaved: () => void }) {
  const [text, setText] = useState('');
  const [result, setResult] = useState<Analysis | null>(null);
  const [view, setView] = useState<'structured' | 'json'>('structured');
  const [mode, setMode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState<'json' | 'summary' | null>(null);
  const [pdfName, setPdfName] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const total = result
    ? result.completed.length + result.in_progress.length + result.pending.length
    : 0;
  const percent = result && total ? Math.round((result.completed.length / total) * 100) : 0;
  const overLimit = text.length > MAX_CHARS;

  function applyResult(analysis: Analysis, nextMode: string) {
    setResult(analysis);
    setMode(nextMode);
    setView('structured');
  }

  async function run() {
    const trimmed = text.trim();
    if (!trimmed) {
      setError('Paste a report first, then run the analysis.');
      return;
    }
    if (overLimit) {
      setError(`Report text must be at most ${MAX_CHARS.toLocaleString('en-US')} characters.`);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await analyzeReport(trimmed);
      applyResult(response.analysis, response.mode);
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleFile(file: File | undefined) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Only .pdf files are accepted.');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setError('PDF must be 5 MB or smaller.');
      return;
    }
    setLoading(true);
    setError(null);
    setPdfName(file.name);
    try {
      const preview = await extractPdf(file);
      setText(preview);
      const response = await analyzePdf(file);
      applyResult(response.analysis, response.mode);
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void handleFile(event.dataTransfer.files?.[0]);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault();
      void run();
    }
  }

  async function copy(kind: 'json' | 'summary') {
    if (!result) return;
    const payload = kind === 'json' ? JSON.stringify(result, null, 2) : buildSummary(result);
    try {
      await navigator.clipboard.writeText(payload);
    } catch {
      setError('Clipboard access was blocked by the browser.');
      return;
    }
    setCopied(kind);
    window.setTimeout(() => setCopied(null), 1800);
  }

  function clearAll() {
    setText('');
    setResult(null);
    setMode(null);
    setError(null);
    setPdfName(null);
  }

  return (
    <div className="analyzer-grid">
      <section className="panel">
        <div className="panel__head">
          <h2 className="panel__title">Input desk</h2>
          <span className="panel__eyebrow">01 · Source</span>
        </div>

        <div className="panel__body stack">
          <div className="presets" role="group" aria-label="Sample reports">
            {PRESETS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                className="preset"
                onClick={() => {
                  setText(preset.text);
                  setPdfName(null);
                  setError(null);
                }}
              >
                {preset.label}
              </button>
            ))}
          </div>

          <label className="field">
            <span className="field__label">
              Technician report
              {mode && <span className="mono">{mode === 'live' ? 'live' : 'mock'}</span>}
            </span>
            <textarea
              className="textarea"
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={onKeyDown}
              placeholder="Paste the technician report here. Example: Project: CIT-30 … instalasi access point selesai … pengujian belum dilakukan karena menunggu akses."
              spellCheck={false}
              aria-describedby="report-counter"
            />
          </label>

          <div className="field__meta" id="report-counter">
            <span className={overLimit ? 'counter--warn' : undefined}>
              {text.length.toLocaleString('en-US')} / {MAX_CHARS.toLocaleString('en-US')} characters
            </span>
            <span>Ctrl / ⌘ + Enter to analyze</span>
          </div>

          <div
            className={`dropzone${dragging ? ' dropzone--active' : ''}`}
            role="button"
            tabIndex={0}
            onClick={() => fileRef.current?.click()}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                fileRef.current?.click();
              }
            }}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <IconUpload />
            <span className="dropzone__text">
              <span>Upload PDF report</span>
              <span className="dropzone__hint">Drag a file here or browse · .pdf · max 5 MB</span>
            </span>
            {pdfName && (
              <span className="file-pill">
                <span className="file-pill__name">{pdfName}</span>
              </span>
            )}
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            tabIndex={-1}
            onChange={(event) => {
              void handleFile(event.target.files?.[0]);
              event.target.value = '';
            }}
          />

          {error && (
            <div className="banner banner--error" role="alert">
              <IconAlert />
              <div className="banner__body">
                <div className="banner__title">Analysis failed</div>
                <div>{error}</div>
              </div>
              <button type="button" className="btn btn--sm" onClick={() => void run()}>
                Retry
              </button>
            </div>
          )}

          <div className="actions">
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => void run()}
              disabled={loading || !text.trim()}
            >
              {loading && <span className="spinner" aria-hidden="true" />}
              {loading ? 'Analyzing…' : 'Analyze report'}
            </button>
            <button
              type="button"
              className="btn btn--quiet"
              onClick={clearAll}
              disabled={loading || (!text && !result)}
            >
              Clear
            </button>
          </div>
        </div>
      </section>

      <section className="panel" aria-live="polite">
        <div className="panel__head">
          <h2 className="panel__title">Structured output</h2>
          <span className="panel__eyebrow">02 · Analysis</span>
        </div>

        {loading && (
          <div className="skeleton-grid" aria-label="Loading analysis">
            <div className="skeleton" />
            <div className="skeleton" />
            <div className="skeleton" />
            <div className="skeleton" />
          </div>
        )}

        {!loading && !result && (
          <div className="empty-state">
            <h3 className="empty-state__title">No analysis yet</h3>
            <p className="empty-state__text">
              Paste a report or upload a PDF on the left. The project code, completion ratio and
              the four status buckets appear here, with a raw JSON view for verification.
            </p>
          </div>
        )}

        {!loading && result && (
          <>
            <div className="summary">
              <div className="summary__top">
                {result.project ? (
                  <span className="project-badge">{result.project}</span>
                ) : (
                  <span className="project-badge project-badge--empty">Unspecified project</span>
                )}
                {result.blockers.length > 0 && (
                  <span className="blocker-alert">
                    <IconAlert size={13} />
                    {result.blockers.length} blocker{result.blockers.length > 1 ? 's' : ''}
                  </span>
                )}
              </div>

              <div className="progress">
                <div
                  className="progress__track"
                  role="progressbar"
                  aria-valuenow={percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Completion ratio"
                >
                  <div className="progress__fill" style={{ width: `${percent}%` }} />
                </div>
                <span className="progress__value">
                  {result.completed.length} / {total} · {percent}%
                </span>
              </div>

              <div className="summary__stats">
                <div className="stat">
                  <span className="stat__value">{total}</span>
                  <span className="stat__label">Task items</span>
                </div>
                <div className="stat">
                  <span className="stat__value">{result.blockers.length}</span>
                  <span className="stat__label">Blockers</span>
                </div>
                <div className="stat">
                  <span className="stat__value">{percent}%</span>
                  <span className="stat__label">Complete</span>
                </div>
              </div>
            </div>

            <div className="toolbar">
              <div className="segmented" role="group" aria-label="Output format">
                <button
                  type="button"
                  className={`segmented__btn${view === 'structured' ? ' segmented__btn--active' : ''}`}
                  onClick={() => setView('structured')}
                >
                  Structured
                </button>
                <button
                  type="button"
                  className={`segmented__btn${view === 'json' ? ' segmented__btn--active' : ''}`}
                  onClick={() => setView('json')}
                >
                  Raw JSON
                </button>
              </div>

              <div className="toolbar__right">
                <button type="button" className="btn btn--quiet btn--sm" onClick={() => void copy('json')}>
                  {copied === 'json' ? <IconCheck /> : <IconCopy />}
                  {copied === 'json' ? 'Copied' : 'Copy JSON'}
                </button>
                <button
                  type="button"
                  className="btn btn--quiet btn--sm"
                  onClick={() => void copy('summary')}
                >
                  {copied === 'summary' ? <IconCheck /> : <IconCopy />}
                  {copied === 'summary' ? 'Copied' : 'Copy summary'}
                </button>
              </div>
            </div>

            {view === 'structured' ? (
              <div className="status-grid">
                {STATUS.map(({ key, label }) => (
                  <article key={key} className={`status-card status-card--${key}`}>
                    <div className="status-card__head">
                      <span className="status-card__label">{label}</span>
                      <span className="status-card__count">{result[key].length}</span>
                    </div>
                    {result[key].length ? (
                      <ul className="status-card__list">
                        {result[key].map((item) => (
                          <li key={item} className="status-card__item">
                            {item}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <span className="status-card__empty">None reported</span>
                    )}
                  </article>
                ))}
              </div>
            ) : (
              <pre className="raw-json">{JSON.stringify(result, null, 2)}</pre>
            )}
          </>
        )}
      </section>
    </div>
  );
}
