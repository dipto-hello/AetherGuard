import React, { useCallback, useEffect, useState } from 'react';
import { Boxes, Play, Plus, Trash2 } from 'lucide-react';
import type { SimulateToolResult, ToolPolicy, ToolPolicyMode, ToolRiskTier } from '../types';
import {
  deleteToolPolicy,
  fetchToolPolicies,
  simulateToolCall,
  upsertToolPolicy,
} from '../api';
import { formatLatencyMs } from '../observabilityHelpers';

interface ToolGatewayProps {
  onActionQueued?: () => unknown;
  onOpenApprovals?: () => void;
}

const PRESETS = [
  {
    label: 'Safe CRM note (Allow)',
    tool: 'update_crm_note',
    agentId: 'crm-bot',
    args: { ticket_id: 'T-1001', note: 'Customer notified about refund status.' },
  },
  {
    label: 'Outbound email (Approval)',
    tool: 'send_customer_email',
    agentId: 'crm-bot',
    args: { to: 'customer@example.com', subject: 'Order Update', body: 'Your claim is under review.' },
  },
  {
    label: 'Bulk export (Block)',
    tool: 'export_bulk_records',
    agentId: 'export-bot',
    args: { table: 'orders', format: 'csv' },
  },
];

export const ToolGateway: React.FC<ToolGatewayProps> = ({ onActionQueued, onOpenApprovals }) => {
  const [tools, setTools] = useState<ToolPolicy[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Register custom tool form
  const [newName, setNewName] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [newTier, setNewTier] = useState<ToolRiskTier>('medium');
  const [newMode, setNewMode] = useState<ToolPolicyMode>('approval_required');
  const [newRpm, setNewRpm] = useState('20');

  // Simulator state
  const [simTool, setSimTool] = useState('update_crm_note');
  const [simAgent, setSimAgent] = useState('crm-bot');
  const [simArgs, setSimArgs] = useState(JSON.stringify(PRESETS[0].args, null, 2));
  const [simRunning, setSimRunning] = useState(false);
  const [simResult, setSimResult] = useState<SimulateToolResult | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTools(await fetchToolPolicies());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load tool policies.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetchToolPolicies()
      .then((list) => {
        if (active) setTools(list);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Could not load tool policies.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  const handleUpdateMode = async (tool: ToolPolicy, mode: ToolPolicyMode, enabled = tool.enabled) => {
    setError(null);
    setNotice(null);
    try {
      await upsertToolPolicy(tool.tool_name, {
        description: tool.description,
        risk_tier: tool.risk_tier,
        mode,
        max_calls_per_minute: tool.max_calls_per_minute,
        max_cost_micros_per_hour: tool.max_cost_micros_per_hour,
        enabled,
      });
      setNotice(`Updated policy for ${tool.tool_name}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update tool policy.');
    }
  };

  const handleRegister = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const cleaned = newName.trim().toLowerCase();
    if (!/^[a-z][a-z0-9_]*$/.test(cleaned)) {
      setError('Tool name must start with a letter and use lowercase letters, digits, or underscores.');
      return;
    }
    try {
      await upsertToolPolicy(cleaned, {
        description: newDesc.trim() || `Custom governed tool ${cleaned}`,
        risk_tier: newTier,
        mode: newMode,
        max_calls_per_minute: Math.max(1, Number(newRpm) || 20),
        max_cost_micros_per_hour: 5_000_000,
        enabled: true,
      });
      setNewName('');
      setNewDesc('');
      setNotice(`Registered custom tool ${cleaned}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not register tool.');
    }
  };

  const handleDelete = async (toolName: string) => {
    setError(null);
    setNotice(null);
    try {
      await deleteToolPolicy(toolName);
      setNotice(`Deleted ${toolName}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete tool.');
    }
  };

  const handleSimulate = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setSimResult(null);
    let parsedArgs: Record<string, unknown>;
    try {
      parsedArgs = JSON.parse(simArgs || '{}');
      if (!parsedArgs || typeof parsedArgs !== 'object' || Array.isArray(parsedArgs)) {
        throw new Error('Arguments must be a JSON object.');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid JSON arguments.');
      return;
    }
    setSimRunning(true);
    try {
      const result = await simulateToolCall({
        tool: simTool.trim(),
        agent_id: simAgent.trim() || 'gateway-agent',
        arguments: parsedArgs,
      });
      setSimResult(result);
      if (result.pending_approval) {
        await onActionQueued?.();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed.');
    } finally {
      setSimRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-borderSubtle pb-5">
        <h1 className="text-2xl font-semibold tracking-tight text-white flex items-center gap-2">
          <Boxes className="w-6 h-6 text-brand-400" aria-hidden="true" />
          Tool Gateway &amp; Policy Registry
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Register any AI agent tool, set runtime enforcement mode (allow, approval required, or block), and simulate governed execution.
        </p>
      </div>

      {error && <p role="alert" className="rounded-lg border border-red-800 bg-red-950/40 p-3 text-sm text-red-200">{error}</p>}
      {notice && <p role="status" className="rounded-lg border border-emerald-800 bg-emerald-950/40 p-3 text-sm text-emerald-200">{notice}</p>}

      {/* Live Gateway Simulator */}
      <section className="rounded-xl border border-borderSubtle bg-surface p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-white">Live Gateway Simulator</h2>
          <div className="flex flex-wrap gap-2">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setSimTool(p.tool);
                  setSimAgent(p.agentId);
                  setSimArgs(JSON.stringify(p.args, null, 2));
                  setSimResult(null);
                }}
                className="rounded-md border border-borderStrong bg-surfaceCard px-2.5 py-1 text-xs text-slate-300 hover:bg-borderSubtle cursor-pointer"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSimulate} className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-3">
            <label className="block text-xs text-slate-300">
              Tool name
              <input
                value={simTool}
                onChange={(e) => setSimTool(e.target.value)}
                list="registered-tools"
                className="mt-1 w-full rounded-lg border border-borderStrong bg-background p-2.5 text-sm font-mono text-white"
              />
              <datalist id="registered-tools">
                {tools.map((t) => (
                  <option key={t.tool_name} value={t.tool_name} />
                ))}
              </datalist>
            </label>
            <label className="block text-xs text-slate-300">
              Agent ID (circuit breaker key)
              <input
                value={simAgent}
                onChange={(e) => setSimAgent(e.target.value)}
                className="mt-1 w-full rounded-lg border border-borderStrong bg-background p-2.5 text-sm font-mono text-white"
              />
            </label>
            <button
              type="submit"
              disabled={simRunning}
              className="rounded-md bg-brand-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-brand-400 disabled:opacity-50 flex items-center gap-1.5 cursor-pointer"
            >
              <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
              {simRunning ? 'Evaluating…' : 'Invoke through gateway'}
            </button>
          </div>
          <label className="block text-xs text-slate-300">
            Tool arguments (JSON)
            <textarea
              rows={6}
              value={simArgs}
              onChange={(e) => setSimArgs(e.target.value)}
              className="mt-1 w-full rounded-lg border border-borderStrong bg-background p-2.5 text-xs font-mono text-slate-100"
            />
          </label>
        </form>

        {simResult && (
          <div
            role="status"
            className={`rounded-lg border p-4 text-xs font-mono space-y-1.5 ${
              simResult.verdict === 'ALLOWED'
                ? 'border-emerald-700 bg-emerald-950/30 text-emerald-200'
                : simResult.verdict === 'APPROVAL_REQUIRED'
                ? 'border-amber-700 bg-amber-950/30 text-amber-200'
                : 'border-red-700 bg-red-950/30 text-red-200'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-bold text-sm">{simResult.verdict} · {simResult.tool}</span>
              <span>{formatLatencyMs(simResult.latency_ms)} · trace {simResult.trace_id.slice(0, 10)}…</span>
            </div>
            <p className="text-slate-200">{simResult.reason}</p>
            {simResult.pending_approval && onOpenApprovals && (
              <button
                type="button"
                onClick={onOpenApprovals}
                className="underline font-semibold text-amber-300 hover:text-amber-200 cursor-pointer"
              >
                Open Approvals desk to review →
              </button>
            )}
          </div>
        )}
      </section>

      {/* Tool Policy Registry */}
      <section className="rounded-xl border border-borderSubtle bg-surface p-6 space-y-4">
        <h2 className="text-base font-semibold text-white">Registered Tool Policies ({tools.length})</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading tools…</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-borderStrong text-[11px] font-mono uppercase text-slate-400">
                  <th className="py-2 px-3">Tool</th>
                  <th className="py-2 px-3">Risk</th>
                  <th className="py-2 px-3">Enforcement Mode</th>
                  <th className="py-2 px-3">Rate Cap</th>
                  <th className="py-2 px-3">Enabled</th>
                  <th className="py-2 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderSubtle">
                {tools.map((t) => (
                  <tr key={t.tool_name}>
                    <td className="py-2.5 px-3">
                      <p className="font-mono font-semibold text-brand-400">{t.tool_name}</p>
                      <p className="text-[11px] text-slate-400">{t.description}</p>
                    </td>
                    <td className="py-2.5 px-3 font-mono uppercase text-slate-300">{t.risk_tier}</td>
                    <td className="py-2.5 px-3">
                      <select
                        value={t.mode}
                        onChange={(e) => handleUpdateMode(t, e.target.value as ToolPolicyMode)}
                        className="rounded border border-borderStrong bg-background px-2 py-1 text-xs font-mono text-white"
                      >
                        <option value="allow">allow</option>
                        <option value="approval_required">approval_required</option>
                        <option value="block">block</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-slate-300">{t.max_calls_per_minute}/min</td>
                    <td className="py-2.5 px-3">
                      <input
                        type="checkbox"
                        checked={t.enabled}
                        onChange={(e) => handleUpdateMode(t, t.mode, e.target.checked)}
                        aria-label={`Enable ${t.tool_name}`}
                      />
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      {t.built_in ? (
                        <span className="text-[10px] font-mono text-slate-500">built-in</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleDelete(t.tool_name)}
                          className="rounded p-1.5 text-red-400 hover:bg-red-500/10 cursor-pointer"
                          title={`Delete ${t.tool_name}`}
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <form onSubmit={handleRegister} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 pt-4 border-t border-borderSubtle items-end">
          <label className="text-xs text-slate-300">
            New tool name
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="issue_store_credit"
              required
              className="mt-1 w-full rounded border border-borderStrong bg-background px-2.5 py-2 text-xs font-mono text-white"
            />
          </label>
          <label className="text-xs text-slate-300 lg:col-span-2">
            Description
            <input
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="What this tool does"
              className="mt-1 w-full rounded border border-borderStrong bg-background px-2.5 py-2 text-xs text-white"
            />
          </label>
          <label className="text-xs text-slate-300">
            Risk tier
            <select
              value={newTier}
              onChange={(e) => setNewTier(e.target.value as ToolRiskTier)}
              className="mt-1 w-full rounded border border-borderStrong bg-background px-2.5 py-2 text-xs font-mono text-white"
            >
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
              <option value="critical">critical</option>
            </select>
          </label>
          <label className="text-xs text-slate-300">
            Mode / RPM
            <div className="mt-1 flex gap-1.5">
              <select
                value={newMode}
                onChange={(e) => setNewMode(e.target.value as ToolPolicyMode)}
                className="min-w-0 flex-1 rounded border border-borderStrong bg-background px-1.5 py-2 text-xs font-mono text-white"
              >
                <option value="allow">allow</option>
                <option value="approval_required">approval</option>
                <option value="block">block</option>
              </select>
              <input
                type="number"
                min={1}
                value={newRpm}
                onChange={(e) => setNewRpm(e.target.value)}
                aria-label="Calls per minute"
                className="w-14 rounded border border-borderStrong bg-background px-1.5 py-2 text-xs font-mono text-white"
              />
            </div>
          </label>
          <button
            type="submit"
            className="min-h-[2.25rem] rounded-md bg-emerald-400 px-3 py-2 text-xs font-bold text-slate-950 hover:bg-emerald-300 flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            Register tool
          </button>
        </form>
      </section>
    </div>
  );
};
