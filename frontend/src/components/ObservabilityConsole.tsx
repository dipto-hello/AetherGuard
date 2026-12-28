import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Download,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Zap,
} from 'lucide-react';
import type { AgentOpsMetrics, AgentTraceRecord } from '../types';
import {
  exportOtlpTraces,
  fetchAgentOpsMetrics,
  fetchAgentOpsTraces,
  resetCircuitBreaker,
  tripCircuitBreaker,
  updateCircuitBreaker,
} from '../api';
import { formatCostUsd, formatLatencyMs, spanWidthPercent } from '../observabilityHelpers';

const verdictBadge = (verdict: string) => {
  if (verdict === 'ALLOWED') return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30';
  if (verdict === 'APPROVAL_REQUIRED') return 'bg-amber-500/20 text-amber-300 border-amber-500/30';
  return 'bg-red-500/20 text-red-300 border-red-500/30';
};

export const ObservabilityConsole: React.FC = () => {
  const [metrics, setMetrics] = useState<AgentOpsMetrics | null>(null);
  const [traces, setTraces] = useState<AgentTraceRecord[]>([]);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyBreaker, setBusyBreaker] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, t] = await Promise.all([fetchAgentOpsMetrics(), fetchAgentOpsTraces(50)]);
      setMetrics(m);
      setTraces(t);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load observability telemetry.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([fetchAgentOpsMetrics(), fetchAgentOpsTraces(50)])
      .then(([m, t]) => {
        if (!active) return;
        setMetrics(m);
        setTraces(t);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Could not load observability telemetry.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  const handleExportOtlp = async () => {
    setError(null);
    setNotice(null);
    try {
      const otlp = await exportOtlpTraces(100);
      const blob = new Blob([JSON.stringify(otlp, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `aetherguard-otlp-traces-${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice('Exported OTLP/JSON traces.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not export OTLP JSON.');
    }
  };

  const handleTrip = async (agentId: string) => {
    setBusyBreaker(agentId);
    setError(null);
    setNotice(null);
    try {
      await tripCircuitBreaker(agentId, 'Emergency kill switch activated from Observability console');
      setNotice(`Circuit breaker opened for ${agentId}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not trip circuit breaker.');
    } finally {
      setBusyBreaker(null);
    }
  };

  const handleReset = async (agentId: string) => {
    setBusyBreaker(agentId);
    setError(null);
    setNotice(null);
    try {
      await resetCircuitBreaker(agentId);
      setNotice(`Circuit breaker reset (recovered) for ${agentId}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reset circuit breaker.');
    } finally {
      setBusyBreaker(null);
    }
  };

  const handleThresholdChange = async (agentId: string, nextThreshold: number) => {
    if (!Number.isInteger(nextThreshold) || nextThreshold < 1) return;
    setBusyBreaker(agentId);
    setError(null);
    try {
      await updateCircuitBreaker(agentId, { failure_threshold: nextThreshold });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update failure threshold.');
    } finally {
      setBusyBreaker(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-borderSubtle pb-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white flex items-center gap-2">
            <Activity className="w-6 h-6 text-brand-400" aria-hidden="true" />
            Observability &amp; Circuit Breakers
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Non-PII traces, latency percentiles, estimated LLM cost, OTLP export, and emergency kill switches.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleExportOtlp}
            className="min-h-[2.25rem] rounded-md border border-borderStrong bg-surfaceCard px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-borderSubtle flex items-center gap-1.5 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-brand-400" aria-hidden="true" />
            Export OTLP JSON
          </button>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="min-h-[2.25rem] rounded-md bg-brand-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-brand-400 disabled:opacity-50 flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {error && <p role="alert" className="rounded-lg border border-red-800 bg-red-950/40 p-3 text-sm text-red-200">{error}</p>}
      {notice && <p role="status" className="rounded-lg border border-emerald-800 bg-emerald-950/40 p-3 text-sm text-emerald-200">{notice}</p>}

      {metrics && (
        <dl className="grid grid-cols-2 lg:grid-cols-5 gap-4">
          {[
            ['Total traces', String(metrics.total_traces), `${metrics.verdict_counts.ALLOWED ?? 0} allow · ${metrics.verdict_counts.APPROVAL_REQUIRED ?? 0} review · ${metrics.verdict_counts.BLOCKED ?? 0} block`],
            ['p50 latency', formatLatencyMs(metrics.p50_latency_ms), 'Median end-to-end'],
            ['p95 latency', formatLatencyMs(metrics.p95_latency_ms), 'Tail latency'],
            ['Est. tokens', metrics.total_tokens.toLocaleString('en-US'), `${metrics.total_input_tokens} in / ${metrics.total_output_tokens} out`],
            ['Est. LLM cost', formatCostUsd(metrics.total_cost_micros), 'Reference estimate (USD)'],
          ].map(([label, value, hint]) => (
            <div key={label} className="rounded-xl border border-borderSubtle bg-surface p-4 space-y-1">
              <dt className="text-xs text-slate-400">{label}</dt>
              <dd className="text-lg font-mono font-bold text-white">{value}</dd>
              <p className="text-[11px] text-slate-500">{hint}</p>
            </div>
          ))}
        </dl>
      )}

      {/* Circuit Breakers */}
      <section className="rounded-xl border border-borderSubtle bg-surface p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <Zap className="w-4 h-4 text-amber-400" aria-hidden="true" />
            Agent Circuit Breakers &amp; Kill Switch
          </h2>
          <span className="text-xs font-mono text-slate-400">
            {metrics?.open_circuit_breakers ?? 0} halted
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {(metrics?.circuit_breakers ?? []).map((cb) => {
            const isOpen = cb.state === 'open';
            return (
              <div
                key={cb.agent_id}
                className={`rounded-xl border p-4 space-y-3 bg-background ${
                  isOpen ? 'border-red-500/60' : 'border-borderSubtle'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isOpen ? (
                      <ShieldAlert className="w-4 h-4 text-red-400" aria-hidden="true" />
                    ) : (
                      <ShieldCheck className="w-4 h-4 text-emerald-400" aria-hidden="true" />
                    )}
                    <span className="font-mono text-sm font-bold text-white">{cb.agent_id}</span>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                      isOpen
                        ? 'bg-red-500/20 text-red-300 border-red-500/40'
                        : 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                    }`}
                  >
                    {cb.state}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs font-mono text-slate-300">
                  <div>
                    <span className="text-slate-500">Failures: </span>
                    {cb.consecutive_failures} / {cb.failure_threshold}
                  </div>
                  <div>
                    <span className="text-slate-500">Hourly cap: </span>
                    {formatCostUsd(cb.hourly_cost_limit_micros)}
                  </div>
                </div>

                {cb.tripped_reason && (
                  <p className="rounded border border-red-800/60 bg-red-950/30 p-2 text-xs text-red-200 break-words">
                    {cb.tripped_reason}
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-borderSubtle">
                  <label className="flex items-center gap-1.5 text-xs text-slate-400">
                    Trip after
                    <input
                      type="number"
                      min={1}
                      max={100}
                      defaultValue={cb.failure_threshold}
                      onBlur={(e) => handleThresholdChange(cb.agent_id, Number(e.target.value))}
                      className="w-16 rounded border border-borderStrong bg-surface px-2 py-1 text-xs font-mono text-white"
                    />
                    fails
                  </label>
                  <div className="flex gap-2">
                    {isOpen ? (
                      <button
                        type="button"
                        disabled={busyBreaker === cb.agent_id}
                        onClick={() => handleReset(cb.agent_id)}
                        className="rounded-md bg-emerald-400 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-300 disabled:opacity-50 cursor-pointer"
                      >
                        Reset (Recover)
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={busyBreaker === cb.agent_id}
                        onClick={() => handleTrip(cb.agent_id)}
                        className="rounded-md border border-red-500/40 px-3 py-1.5 text-xs font-semibold text-red-300 hover:bg-red-500/10 disabled:opacity-50 cursor-pointer"
                      >
                        Trip Kill Switch
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
          {!loading && (metrics?.circuit_breakers?.length ?? 0) === 0 && (
            <p className="text-sm text-slate-400">No circuit breakers registered yet.</p>
          )}
        </div>
      </section>

      {/* Per-Tool Breakdown */}
      {metrics && metrics.by_tool.length > 0 && (
        <section className="rounded-xl border border-borderSubtle bg-surface p-6 space-y-3">
          <h2 className="text-base font-semibold text-white">Latency &amp; Verdict Breakdown by Tool</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono border-collapse">
              <thead>
                <tr className="border-b border-borderStrong text-[11px] uppercase text-slate-400">
                  <th className="py-2 px-3">Tool</th>
                  <th className="py-2 px-3">Calls</th>
                  <th className="py-2 px-3">Allowed</th>
                  <th className="py-2 px-3">Review</th>
                  <th className="py-2 px-3">Blocked</th>
                  <th className="py-2 px-3">Avg Latency</th>
                  <th className="py-2 px-3 text-right">Est. Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle">
                {metrics.by_tool.map((t) => (
                  <tr key={t.tool_name}>
                    <td className="py-2 px-3 text-brand-400 font-semibold">{t.tool_name}</td>
                    <td className="py-2 px-3 text-white">{t.total_calls}</td>
                    <td className="py-2 px-3 text-emerald-300">{t.allowed}</td>
                    <td className="py-2 px-3 text-amber-300">{t.approval_required}</td>
                    <td className="py-2 px-3 text-red-300">{t.blocked}</td>
                    <td className="py-2 px-3 text-slate-300">{formatLatencyMs(t.avg_latency_ms)}</td>
                    <td className="py-2 px-3 text-right text-slate-300">{formatCostUsd(t.total_cost_micros)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Trace Waterfall */}
      <section className="rounded-xl border border-borderSubtle bg-surface p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">Recent Execution Traces</h2>
          <span className="text-xs font-mono text-slate-400">{traces.length} shown</span>
        </div>

        {traces.length === 0 ? (
          <div className="rounded-xl border border-dashed border-borderStrong bg-background/40 p-8 text-center text-xs font-mono text-slate-400">
            No traces recorded yet. Run a governed call in &ldquo;Tool gateway&rdquo; or submit a refund request to see span waterfalls here.
          </div>
        ) : (
          <div className="space-y-2">
            {traces.map((tr) => {
              const isOpen = expanded === tr.trace_id;
              return (
                <div key={tr.trace_id} className="rounded-lg border border-borderSubtle bg-background">
                  <button
                    type="button"
                    onClick={() => setExpanded(isOpen ? null : tr.trace_id)}
                    className="w-full px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-left text-xs font-mono hover:bg-surfaceCard/60 cursor-pointer"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {isOpen ? (
                        <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                      ) : (
                        <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                      )}
                      <span className="text-brand-400 font-semibold">{tr.tool_name}</span>
                      <span className="text-slate-500">({tr.agent_id})</span>
                      <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${verdictBadge(tr.verdict)}`}>
                        {tr.verdict}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-4 text-slate-400">
                      <span>{tr.model || tr.provider}</span>
                      <span>{formatLatencyMs(tr.latency_ms)}</span>
                      <span>{tr.input_tokens + tr.output_tokens} tok</span>
                      <span>{formatCostUsd(tr.estimated_cost_micros)}</span>
                    </div>
                  </button>

                  {isOpen && (
                    <div className="border-t border-borderSubtle px-4 py-3 space-y-2 bg-surface/40">
                      <p className="text-[11px] font-mono text-slate-500 break-all">
                        trace_id: {tr.trace_id} · action_id: {tr.action_id || 'none'} · created: {tr.created_at}
                      </p>
                      <div className="space-y-1.5">
                        {tr.spans.map((sp) => {
                          const width = spanWidthPercent(sp.latency_ms, tr.latency_ms);
                          const barColor =
                            sp.status === 'blocked' || sp.status === 'error'
                              ? 'bg-red-400'
                              : sp.status === 'pending'
                              ? 'bg-amber-400'
                              : sp.status === 'skipped'
                              ? 'bg-slate-600'
                              : 'bg-emerald-400';
                          return (
                            <div key={sp.span_id} className="grid grid-cols-12 items-center gap-2 text-xs font-mono">
                              <span className="col-span-4 sm:col-span-3 truncate text-slate-200">{sp.name}</span>
                              <div className="col-span-5 sm:col-span-7 h-2.5 rounded bg-slate-800 overflow-hidden">
                                <div className={`h-full rounded ${barColor}`} style={{ width: `${width}%` }} />
                              </div>
                              <span className="col-span-3 sm:col-span-2 text-right text-slate-400">
                                {formatLatencyMs(sp.latency_ms)}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
};
