'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import RunPanel from '../../components/RunPanel';
import { api } from '../../lib/api';
import type { ProviderInfo, RunResponse, ScenarioMeta } from '../../lib/types';

type Phase = 'idle' | 'left' | 'right' | 'done';

const STORAGE_KEY = 'incidentforge:compare:v1';

interface SavedState {
  scenarioId: string;
  leftProvider: string;
  leftModel: string;
  rightProvider: string;
  rightModel: string;
  leftRunId: string | null;
  rightRunId: string | null;
  phase: Phase;
}

function loadSaved(): SavedState | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as SavedState) : null;
  } catch {
    return null;
  }
}

function saveState(state: SavedState) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // ignore storage failures
  }
}

function clearState() {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

export default function ComparePage() {
  const [scenarios, setScenarios] = useState<ScenarioMeta[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [scenarioId, setScenarioId] = useState('');
  const [leftProvider, setLeftProvider] = useState('');
  const [leftModel, setLeftModel] = useState('');
  const [rightProvider, setRightProvider] = useState('');
  const [rightModel, setRightModel] = useState('');

  const [leftRun, setLeftRun] = useState<RunResponse | null>(null);
  const [rightRun, setRightRun] = useState<RunResponse | null>(null);
  const [phase, setPhase] = useState<Phase>('idle');
  const [error, setError] = useState<string | null>(null);
  const rightStarted = useRef(false);

  useEffect(() => {
    const load = async () => {
      try {
        const [s, p] = await Promise.all([api.scenarios.list(), api.providers.list()]);
        setScenarios(s);
        setProviders(p);
        const available = p.filter(x => x.available);
        const first = available[0] ?? p[0];
        const second = available[1] ?? first;

        const saved = loadSaved();
        if (saved) {
          setScenarioId(saved.scenarioId || (s[0]?.id ?? ''));
          setLeftProvider(saved.leftProvider || first?.provider_id || '');
          setLeftModel(saved.leftModel || first?.models[0] || '');
          setRightProvider(saved.rightProvider || second?.provider_id || '');
          setRightModel(saved.rightModel || second?.models[0] || '');
          // Validate restored phase against run IDs so a stale state never
          // leaves a panel incorrectly queued/waiting.
          const restoredLeft = saved.leftRunId ? ({ run_id: saved.leftRunId } as RunResponse) : null;
          const restoredRight = saved.rightRunId ? ({ run_id: saved.rightRunId } as RunResponse) : null;
          setLeftRun(restoredLeft);
          setRightRun(restoredRight);
          let restoredPhase: Phase = 'idle';
          if (restoredLeft && restoredRight) {
            restoredPhase = saved.phase === 'done' ? 'done' : 'right';
          } else if (restoredLeft) {
            restoredPhase = 'left';
          }
          setPhase(restoredPhase);
          rightStarted.current = Boolean(restoredRight) || restoredPhase === 'done';
        } else {
          if (s[0]) setScenarioId(s[0].id);
          if (first) {
            setLeftProvider(first.provider_id);
            setLeftModel(first.models[0] ?? '');
          }
          if (second) {
            setRightProvider(second.provider_id);
            setRightModel(second.models[0] ?? '');
          }
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed to load scenarios/providers');
      }
    };
    load();
  }, []);

  // Persist comparison state so a refresh doesn't lose the runs.
  useEffect(() => {
    saveState({
      scenarioId,
      leftProvider,
      leftModel,
      rightProvider,
      rightModel,
      leftRunId: leftRun?.run_id ?? null,
      rightRunId: rightRun?.run_id ?? null,
      phase,
    });
  }, [scenarioId, leftProvider, leftModel, rightProvider, rightModel, leftRun, rightRun, phase]);

  const selectedScenario = scenarios.find(s => s.id === scenarioId);
  const leftProviderInfo = providers.find(p => p.provider_id === leftProvider);
  const rightProviderInfo = providers.find(p => p.provider_id === rightProvider);
  const running = phase === 'left' || phase === 'right';

  const startRun = useCallback(async (provider: string, model: string) => {
    if (!selectedScenario) throw new Error('Select a scenario first');
    return api.runs.start({
      scenario_id: selectedScenario.id,
      scenario_version: selectedScenario.version,
      provider,
      model,
      temperature: 0,
    });
  }, [selectedScenario]);

  const handleStart = async () => {
    if (!selectedScenario || !leftProvider || !leftModel) return;
    setError(null);
    setLeftRun(null);
    setRightRun(null);
    rightStarted.current = false;
    try {
      const run = await startRun(leftProvider, leftModel);
      setLeftRun(run);
      setPhase('left');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to start left run');
    }
  };

  // Lab lock: only start the right run once the left run is terminal.
  const handleLeftTerminal = useCallback(async () => {
    if (rightStarted.current) return;
    rightStarted.current = true;
    try {
      const run = await startRun(rightProvider, rightModel);
      setRightRun(run);
      setPhase('right');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to start right run');
      setPhase('done');
    }
  }, [startRun, rightProvider, rightModel]);

  const handleRightTerminal = useCallback(() => setPhase('done'), []);

  const handleReset = () => {
    clearState();
    setLeftRun(null);
    setRightRun(null);
    setPhase('idle');
    setError(null);
    rightStarted.current = false;
  };

  return (
    <div className="page">
      <div className="page-header">
        <div className="page-title">Model Comparison</div>
        <div className="page-subtitle">
          Run the same scenario against two models sequentially (one lab at a time).
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="section-title">Comparison setup</div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div style={{ flex: 2, minWidth: 200 }}>
            <label>Scenario</label>
            <select
              value={scenarioId}
              onChange={e => setScenarioId(e.target.value)}
              disabled={running}
              style={{ width: '100%' }}
            >
              {!scenarios.length && <option value="">No scenarios loaded</option>}
              {scenarios.map(s => (
                <option key={s.id} value={s.id}>{s.title}</option>
              ))}
            </select>
          </div>

          <div style={{ flex: 1, minWidth: 150 }}>
            <label>Left provider</label>
            <select
              value={leftProvider}
              onChange={e => {
                setLeftProvider(e.target.value);
                const p = providers.find(x => x.provider_id === e.target.value);
                setLeftModel(p?.models[0] ?? '');
              }}
              disabled={running}
              style={{ width: '100%' }}
            >
              {providers.map(p => (
                <option key={p.provider_id} value={p.provider_id} disabled={!p.available}>
                  {p.display_name}{!p.available ? ' (not configured)' : ''}
                </option>
              ))}
              {!providers.length && <option value="">No providers</option>}
            </select>
          </div>
          <div style={{ flex: 1, minWidth: 150 }}>
            <label>Left model</label>
            <select
              value={leftModel}
              onChange={e => setLeftModel(e.target.value)}
              disabled={running}
              style={{ width: '100%' }}
            >
              {(leftProviderInfo?.models ?? []).map(m => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </div>

          <div style={{ flex: 1, minWidth: 150 }}>
            <label>Right provider</label>
            <select
              value={rightProvider}
              onChange={e => {
                setRightProvider(e.target.value);
                const p = providers.find(x => x.provider_id === e.target.value);
                setRightModel(p?.models[0] ?? '');
              }}
              disabled={running}
              style={{ width: '100%' }}
            >
              {providers.map(p => (
                <option key={p.provider_id} value={p.provider_id} disabled={!p.available}>
                  {p.display_name}{!p.available ? ' (not configured)' : ''}
                </option>
              ))}
              {!providers.length && <option value="">No providers</option>}
            </select>
          </div>
          <div style={{ flex: 1, minWidth: 150 }}>
            <label>Right model</label>
            <select
              value={rightModel}
              onChange={e => setRightModel(e.target.value)}
              disabled={running}
              style={{ width: '100%' }}
            >
              {(rightProviderInfo?.models ?? []).map(m => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </div>

          {phase === 'idle' || phase === 'done' ? (
            <button
              className="primary"
              onClick={phase === 'done' ? handleReset : handleStart}
              disabled={!selectedScenario || !leftProvider || !leftModel || !rightProvider || !rightModel}
            >
              {phase === 'done' ? 'New comparison' : 'Start comparison'}
            </button>
          ) : (
            <button onClick={handleReset}>Reset</button>
          )}
        </div>

        {error && (
          <div style={{ color: 'var(--red)', fontSize: 12, marginTop: 10 }}>{error}</div>
        )}
      </div>

      <div className="grid-2" style={{ gap: 16, alignItems: 'start' }}>
        <RunPanel
          title={`${leftProvider || 'Left'}${leftModel ? ` / ${leftModel}` : ''}`}
          runId={leftRun?.run_id ?? null}
          waiting={false}
          onTerminal={handleLeftTerminal}
          allowVerify={phase === 'left'}
        />
        <RunPanel
          title={`${rightProvider || 'Right'}${rightModel ? ` / ${rightModel}` : ''}`}
          runId={rightRun?.run_id ?? null}
          waiting={phase === 'left'}
          onTerminal={handleRightTerminal}
          allowVerify={phase === 'right'}
        />
      </div>

      {phase === 'done' && leftRun && rightRun && (
        <div className="card" style={{ marginTop: 16, fontSize: 13, color: 'var(--text-dim)' }}>
          Comparison complete: {leftRun.status} vs {rightRun.status}.
        </div>
      )}
    </div>
  );
}
