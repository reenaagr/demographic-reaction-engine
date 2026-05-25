import { useState, useEffect, useMemo } from 'react';
import { Agent, EvaluationResult, MetaResponse, ReactionResponse } from './types';
import { InputConsole } from './components/InputConsole';
import { ExecutionSummary } from './components/ExecutionSummary';
import { ArchetypeHeatmap } from './components/ArchetypeHeatmap';
import { AgentDirectory } from './components/AgentDirectory';
import { StanceDistribution } from './components/StanceDistribution';
import { Hero } from './components/Hero';
import { LoadingState } from './components/LoadingState';
import { ErrorBanner } from './components/ErrorBanner';
import { VerbatimGrid } from './components/VerbatimGrid';
import { Footer } from './components/Footer';

interface RunSnapshot {
  pitch: string;
  agents: Agent[];
  result: EvaluationResult;
}

export default function App() {
  const [agentCount, setAgentCount] = useState(1000);
  const [maxAgents, setMaxAgents] = useState(1000);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<RunSnapshot | null>(null);

  useEffect(() => {
    fetch('/api/meta')
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(`meta ${r.status}`))))
      .then((m: MetaResponse) => {
        const cap = Math.min(m.totalAgents, m.maxAgentsPerRequest);
        if (cap > 0) setMaxAgents(cap);
      })
      .catch(err => console.warn('Could not load /api/meta:', err));
  }, []);

  const agentScores = useMemo(() => {
    const map: Record<string, number> = {};
    if (run) for (const a of run.agents) map[a.id] = a.score;
    return map;
  }, [run]);

  const agentQuotes = useMemo(() => {
    const map: Record<string, string> = {};
    if (run) for (const a of run.agents) if (a.quote) map[a.id] = a.quote;
    return map;
  }, [run]);

  const handlePitchSubmit = async (submittedPitch: string, selectedAgentCount: number) => {
    setAgentCount(selectedAgentCount);
    setIsLoading(true);
    setError(null);

    try {
      const response = await fetch('/api/react', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pitch: submittedPitch, count: selectedAgentCount }),
      });

      if (!response.ok) {
        const errDetail = await response.json().catch(() => ({ error: 'Simulating failed' }));
        throw new Error(errDetail.error || errDetail.detail || `Server returned error status ${response.status}`);
      }

      const data: ReactionResponse = await response.json();
      setRun({
        pitch: submittedPitch,
        agents: data.agents || [],
        result: data.result,
      });
    } catch (err: any) {
      console.error(err);
      setError(err.message || "An unexpected error occurred while running the simulation. Make sure you settings secrets are set.");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 pb-16 selection:bg-indigo-600 selection:text-white">
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-8 space-y-8">
        <Hero />

        <InputConsole onSubmit={handlePitchSubmit} isLoading={isLoading} maxAgents={maxAgents} />

        {isLoading && <LoadingState />}

        {error && <ErrorBanner message={error} />}

        {run && !isLoading && (
          <div className="space-y-8 animate-fadeIn">
            <StanceDistribution agents={run.agents} agentScores={agentScores} />
            <ExecutionSummary result={run.result} agentScores={agentScores} agentCount={agentCount} />
            <VerbatimGrid verbatims={run.result.verbatims} />
            <ArchetypeHeatmap agents={run.agents} agentScores={agentScores} result={run.result} agentQuotes={agentQuotes} />
            <AgentDirectory agents={run.agents} agentScores={agentScores} agentQuotes={agentQuotes} />
          </div>
        )}
      </main>

      <Footer />
    </div>
  );
}
