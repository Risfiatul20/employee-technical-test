import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { clearHistory, errorMessage, fetchHistory, sendChat } from '../lib/api';
import type { ChatMessage, User } from '../lib/types';
import { IconArrow } from '../components/Icons';

interface AssistantViewProps {
  user: User | null;
  onOpenReport: (reportId: number) => void;
}

const STARTERS = [
  'What blockers exist on CIT-30?',
  'List all pending tasks across reports',
  'What is still in progress on NET-14?',
];

export default function AssistantView({ user, onOpenReport }: AssistantViewProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const feedRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    fetchHistory()
      .then((history) => {
        if (active) setMessages(history);
      })
      .catch(() => {
        if (active) setMessages([]);
      });
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    const feed = feedRef.current;
    if (feed) feed.scrollTop = feed.scrollHeight;
  }, [messages, loading]);

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || loading) return;
    setQuestion('');
    setError(null);
    setLastQuestion(trimmed);
    setLoading(true);
    setMessages((current) => [...current, { role: 'user', content: trimmed, citations: [] }]);
    try {
      const reply = await sendChat(trimmed);
      setMessages((current) => [
        ...current,
        { role: 'assistant', content: reply.answer, citations: reply.citations },
      ]);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleClear() {
    setError(null);
    try {
      await clearHistory();
      setMessages([]);
      setLastQuestion(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(question);
  }

  return (
    <section className="panel assistant">
      <div className="panel__head">
        <h2 className="panel__title">Ops assistant</h2>
        <div className="actions">
          <span className="panel__eyebrow">Grounded · stored reports</span>
          <button
            type="button"
            className="btn btn--quiet btn--sm"
            onClick={() => void handleClear()}
            disabled={loading || messages.length === 0}
          >
            Clear history
          </button>
        </div>
      </div>

      <div className="chips-row">
        {STARTERS.map((starter) => (
          <button
            key={starter}
            type="button"
            className="preset"
            disabled={loading}
            onClick={() => void send(starter)}
          >
            {starter}
          </button>
        ))}
      </div>

      <div className="assistant__feed" ref={feedRef}>
        {messages.length === 0 && !loading && (
          <div className="empty-state">
            <h3 className="empty-state__title">Ask the stored reports</h3>
            <p className="empty-state__text">
              Answers come only from reports in your scope and always cite the source, e.g.
              [Report #1 · CIT-30]. When the data is not there, the assistant says so.
            </p>
          </div>
        )}

        {messages.map((message, index) => (
          <div
            key={message.id ?? `${message.role}-${index}`}
            className={`message message--${message.role}`}
          >
            <span className="message__role">
              {message.role === 'user' ? 'You' : 'Ops assistant'}
            </span>
            <pre className="message__content">{message.content}</pre>
            {message.role === 'assistant' && message.citations.length > 0 && (
              <div className="citations">
                <span className="citations__label">Sources</span>
                {message.citations.map((citation) => (
                  <button
                    key={`${citation.report_id}-${citation.score}`}
                    type="button"
                    className="citation"
                    onClick={() => onOpenReport(citation.report_id)}
                    title={`Similarity ${citation.score}`}
                  >
                    #{citation.report_id} · {citation.project ?? 'Unspecified'}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="message message--assistant">
            <span className="message__role">Ops assistant</span>
            <pre className="message__content">Retrieving stored reports…</pre>
          </div>
        )}
      </div>

      {error && (
        <div className="banner banner--error assistant__banner" role="alert">
          <span className="banner__body">{error}</span>
          {lastQuestion && (
            <button
              type="button"
              className="btn btn--sm"
              onClick={() => void send(lastQuestion)}
              disabled={loading}
            >
              Retry
            </button>
          )}
        </div>
      )}

      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="assistant-question">
          Question about stored reports
        </label>
        <input
          id="assistant-question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Ask about blockers, pending work or a specific project…"
          autoComplete="off"
        />
        <button type="submit" className="btn btn--primary" disabled={loading || !question.trim()}>
          <IconArrow />
          Ask
        </button>
      </form>
    </section>
  );
}
