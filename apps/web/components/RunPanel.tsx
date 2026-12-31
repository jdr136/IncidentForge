'use client';

import { useEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import CopyMarkdownButton from './CopyMarkdownButton';
import type { RunEvent, RunResponse, RunStatus } from '../lib/types';
import { TERMINAL_STATUSES } from '../lib/types';

interface Props {
  title: string;
  runId: string | null;
  waiting: boolean;
  onTerminal: (run: RunResponse) => void;
  allowVerify?: boolean;
}

function statusDot(status: RunStatus) {
  if (TERMINAL_STATUSES.includes(status)) {
    return status === 'COMPLETED' ? 'dot-ok' : 'dot-fail';
  }
  return 'dot-running';
}

function formatTime(iso: string) {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export default function RunPanel({ title, runId, waiting, onTerminal, allowVerify = false }: Props) {
  const [run, setRun] = useState<RunResponse | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const terminalNotified = useRef(false);
  const onTerminalRef = useRef(onTerminal);

  useEffect(() => {
    onTerminalRef.current = onTerminal;
  }, [onTerminal]);

  // Poll run status while a run id is set.
  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    terminalNotified.current = false;
    setRun(null);
    setEvents([]);
    setError(null);

    const poll = async () => {
      try {
        const r = await api.runs.get(runId);
        if (cancelled) return;
        setRun(r);
        if (TERMINAL_STATUSES.includes(r.status) && !terminalNotified.current) {
          terminalNotified.current = true;
          onTerminalRef.current(r);
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : 'Failed to load run');
        }
      }
    };

    poll();
    const id = setInterval(poll, 3000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [runId]);

  // SSE event stream, deduped by sequence number.
  useEffect(() => {
    if (!runId) return;
    const es = new EventSource(`/api/v1/runs/${runId}/events`);
    es.onmessage = (e) => {
      try {
        const event: RunEvent = JSON.parse(e.data);
        setEvents(prev => {
          if (prev.some(x => x.seq === event.seq)) return prev;
          return [...prev, event].sort((a, b) => a.seq - b.seq);
        });
        setRun(prev => (prev ? { ...prev, status: event.stage } : prev));
        if (TERMINAL_STATUSES.includes(event.stage)) es.close();
      } catch {
        // ignore parse errors
      }
    };
    es.onerror = () => es.close();
    return () => es.close();
  }, [runId]);

  const diagnosisEvent = [...events].reverse().find(e => e.type === 'diagnosis_completed');
  const diagnosis = diagnosisEvent?.payload?.diagnosis as Record<string, unknown> | undefined;
  const evalEvent = [...events].reverse().find(e => e.type === 'evaluation_completed');
  const evaluation = evalEvent?.payload?.evaluation as Record<string, unknown> | undefined;
  const scoreEntries = Array.isArray(evaluation?.component_scores)
    ? (evaluation.component_scores as Array<Record<string, unknown>>).map(
        s => [String(s.dimension), s] as const,
      )
    : Object.entries(evaluation ?? {}).filter(([, v]) => typeof v === 'object' && v !== null && 'score' in (v as object));

  const dot = run ? statusDot(run.status) : waiting ? 'dot-running' : 'dot-idle';

  const handleVerify = async () => {
    if (!runId) return;
    setVerifying(true);
    try {
      await api.runs.verify(runId);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Verification failed');
    } finally {
      setVerifying(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
      <div>
        <div className="page-title" style={{ fontSize: 16 }}>
          <span className={`status-dot ${dot}`} />
          {title}
        </div>
        {run && (
          <div className="page-subtitle">
            {run.status} · {run.run_id}
          </div>
        )}
      </div>

      {error && <div style={{ color: 'var(--red)', fontSize: 12 }}>{error}</div>}

      {waiting ? (
        <div className="card empty-state">Queued — waiting for lab…</div>
      ) : !runId ? (
        <div className="card empty-state">Not started</div>
      ) : (
        <>
          {allowVerify && run?.status === 'AWAITING_VERIFICATION' && (
            <button className="primary" onClick={handleVerify} disabled={verifying}>
              {verifying ? 'Verifying…' : '✓ Verify fix in sandbox'}
            </button>
          )}
          <div>
            <CopyMarkdownButton runId={runId} />
          </div>

          <div className="grid-2" style={{ gap: 12 }}>
            {diagnosis && (
              <div className="card">
                <div className="section-title">AI Diagnosis</div>
                <div style={{ marginBottom: 8 }}>
                  <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>Root cause</span>
                  <div style={{ fontFamily: 'var(--mono)', fontSize: 13, color: 'var(--accent)', marginTop: 2 }}>
                    {diagnosis.root_cause_id as string}
                  </div>
                </div>
                <div style={{ fontSize: 13, color: 'var(--text-dim)', marginBottom: 10 }}>
                  {diagnosis.summary as string}
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>
                  Confidence: {((diagnosis.confidence as number) * 100).toFixed(0)}%
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  Evidence: {Array.isArray(diagnosis.evidence_ids) ? diagnosis.evidence_ids.length : 0}
                </div>
              </div>
            )}

            {evaluation && (
              <div className="card">
                <div className="section-title">Evaluation</div>
                <div style={{
                  display: 'inline-block', padding: '3px 10px', borderRadius: 4,
                  background: evaluation.verification_status === 'passed' ? '#14532d' : '#4c0519',
                  color: evaluation.verification_status === 'passed' ? 'var(--green)' : 'var(--red)',
                  fontSize: 12, fontWeight: 600, marginBottom: 12,
                }}>
                  {evaluation.verification_status === 'passed'
                    ? '✓ Verified fix'
                    : evaluation.verification_status === 'failed'
                      ? '✗ Fix failed'
                      : '~ Not verified'}
                </div>
                {scoreEntries.map(([key, val]) => {
                  const v = val as { score: number; max: number; status: string };
                  if (!('score' in v)) return null;
                  return (
                    <div key={key} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '4px 0', borderBottom: '1px solid var(--border)' }}>
                      <span style={{ color: 'var(--text-muted)', textTransform: 'capitalize' }}>{String(key).replace(/_/g, ' ')}</span>
                      <span>
                        {v.status === 'not_evaluated'
                          ? <span style={{ color: 'var(--text-muted)' }}>—</span>
                          : <span><strong>{v.score}</strong><span style={{ color: 'var(--text-muted)' }}>/{v.max}</span></span>}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}

            {!diagnosis && !evaluation && (
              <div className="card empty-state">
                {run && TERMINAL_STATUSES.includes(run.status)
                  ? 'No diagnosis captured.'
                  : 'Diagnosis will appear here…'}
              </div>
            )}
          </div>

          <details className="card">
            <summary className="section-title" style={{ cursor: 'pointer', marginBottom: 0 }}>
              Event timeline ({events.length})
            </summary>
            <div className="timeline" style={{ marginTop: 10 }}>
              {events.length === 0 && (
                <div className="empty-state">Waiting for events…</div>
              )}
              {events.map(ev => (
                <div key={ev.seq} className="timeline-item">
                  <span className="timeline-time">{formatTime(ev.at)}</span>
                  <span className="timeline-stage">{ev.stage}</span>
                  <span className="timeline-msg">
                    {ev.message}
                    {ev.type === 'tool_observation' && Array.isArray(ev.payload?.evidence_ids) && (
                      <span style={{ color: 'var(--text-muted)', fontSize: 11, marginLeft: 6 }}>
                        [{(ev.payload.evidence_ids as string[]).join(', ')}]
                      </span>
                    )}
                  </span>
                </div>
              ))}
            </div>
          </details>
        </>
      )}
    </div>
  );
}
