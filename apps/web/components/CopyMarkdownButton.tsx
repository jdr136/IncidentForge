'use client';

import { useState } from 'react';
import { api } from '../lib/api';

interface Props {
  runId: string;
  label?: string;
}

export default function CopyMarkdownButton({ runId, label = 'Copy Markdown' }: Props) {
  const [state, setState] = useState<'idle' | 'copying' | 'copied' | 'error'>('idle');

  const handleCopy = async () => {
    setState('copying');
    try {
      const text = await api.runs.reportMarkdown(runId);
      await navigator.clipboard.writeText(text);
      setState('copied');
      setTimeout(() => setState('idle'), 2000);
    } catch {
      setState('error');
      setTimeout(() => setState('idle'), 2500);
    }
  };

  return (
    <button onClick={handleCopy} disabled={state === 'copying'}>
      {state === 'copying'
        ? 'Copying…'
        : state === 'copied'
          ? '✓ Copied'
          : state === 'error'
            ? 'Copy failed'
            : label}
    </button>
  );
}
