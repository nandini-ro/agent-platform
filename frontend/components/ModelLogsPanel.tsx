"use client";

import { useCallback, useEffect, useState } from "react";

import { clearModelCalls, listModelCalls } from "@/services/api";
import type { Agent, LoggedMessage, ModelCall } from "@/types";

const REFRESH_MS = 4000;

/**
 * Each request to a model: what this app sent, and what actually reached the
 * model after the gateway (Agios) blocked, masked or rewrote it.
 */
export function ModelLogsPanel({
  agents,
  selectedAgentId,
  onClose,
}: {
  agents: Agent[];
  selectedAgentId: string | null;
  onClose: () => void;
}) {
  const [agentId, setAgentId] = useState(selectedAgentId ?? "");
  const [calls, setCalls] = useState<ModelCall[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      setCalls(await listModelCalls(agentId || undefined));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoaded(true);
    }
  }, [agentId]);

  // Kept fresh while open, so a message sent in the chat shows up on its own.
  useEffect(() => {
    let cancelled = false;
    const tick = () =>
      listModelCalls(agentId || undefined)
        .then((c) => {
          if (cancelled) return;
          setCalls(c);
          setError(null);
        })
        .catch((e) => !cancelled && setError((e as Error).message))
        .finally(() => !cancelled && setLoaded(true));
    tick();
    const timer = setInterval(tick, REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [agentId]);

  async function clear() {
    if (!confirm("Clear these logs?")) return;
    try {
      await clearModelCalls(agentId || undefined);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40">
      <div className="flex h-full w-full max-w-3xl flex-col bg-white shadow-xl">
        <header className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-5 py-3.5">
          <h2 className="text-base font-semibold tracking-tight text-slate-900">
            Model logs
          </h2>
          <select
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
            className="ml-3 rounded-md border border-slate-300 px-2 py-1 text-sm"
          >
            <option value="">All agents</option>
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={load}
            className="rounded-md border border-slate-300 px-2.5 py-1 text-sm text-slate-600 hover:bg-slate-50"
          >
            Refresh
          </button>
          <button
            type="button"
            onClick={clear}
            className="rounded-md border border-slate-300 px-2.5 py-1 text-sm text-slate-600 hover:bg-slate-50"
          >
            Clear
          </button>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto rounded px-2 py-1 text-sm text-slate-400 hover:bg-slate-100"
          >
            ✕
          </button>
        </header>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <p className="text-xs text-slate-500">
            <b>Sent by this app</b> is the request as it left this app.{" "}
            <b>Reached the model</b> is what the model actually got after the
            gateway was done with it. It shows only when the gateway sends that
            model through the capture URL{" "}
            <code className="rounded bg-slate-100 px-1">/capture/v1</code>.
          </p>

          {error && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </div>
          )}
          {loaded && calls.length === 0 && !error && (
            <p className="py-10 text-center text-sm text-slate-400">
              No calls yet. Send the agent a message and it shows up here.
            </p>
          )}
          {calls.map((call) => (
            <CallCard key={call.id} call={call} />
          ))}
        </div>
      </div>
    </div>
  );
}

function CallCard({ call }: { call: ModelCall }) {
  const sent = call.sent_messages;
  const received = call.received_messages;
  const same = (a: LoggedMessage, b: LoggedMessage) =>
    a.role === b.role && a.content === b.content;

  return (
    <div className="rounded-lg border border-slate-200">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-3 py-2 text-xs">
        <span className="font-medium text-slate-800">{call.agent_name}</span>
        <span className="text-slate-400">
          {new Date(call.created_at).toLocaleString()}
        </span>
        {(call.received_model || call.model) && (
          <span className="text-slate-400">
            model: {call.received_model || call.model}
          </span>
        )}
        {call.tools.length > 0 && (
          <span className="text-slate-400">tools: {call.tools.join(", ")}</span>
        )}
        <span className="ml-auto">
          <Status call={call} />
        </span>
      </div>

      {call.error && (
        <div className="border-b border-slate-100 bg-red-50 px-3 py-2 font-mono text-xs text-red-700 whitespace-pre-wrap break-words">
          {call.error}
        </div>
      )}

      <div className="grid gap-px bg-slate-100 md:grid-cols-2">
        <Column title="Sent by this app">
          {sent ? (
            sent.map((m, i) => (
              <Bubble
                key={i}
                message={m}
                note={
                  received && !received.some((r) => same(r, m))
                    ? "Not in what reached the model"
                    : undefined
                }
              />
            ))
          ) : (
            <Empty>Not sent by this app.</Empty>
          )}
        </Column>
        <Column title="Reached the model">
          {received ? (
            received.map((m, i) => (
              <Bubble
                key={i}
                message={m}
                note={
                  sent && !sent.some((s) => same(s, m))
                    ? "Changed or added by the gateway"
                    : undefined
                }
              />
            ))
          ) : call.status === "error" ? (
            <Empty>Nothing reached the model: the gateway refused the call.</Empty>
          ) : call.status === "pending" ? (
            <Empty>Waiting for the gateway…</Empty>
          ) : (
            <Empty>
              Not captured. Route this model through the capture URL to see
              what the model received.
            </Empty>
          )}
        </Column>
      </div>
    </div>
  );
}

function Status({ call }: { call: ModelCall }) {
  const [label, tone] = call.received_messages
    ? ["Reached the model", "bg-emerald-50 text-emerald-700"]
    : call.status === "error"
      ? ["Refused", "bg-red-50 text-red-700"]
      : call.status === "pending"
        ? ["Waiting", "bg-slate-100 text-slate-600"]
        : ["Answered", "bg-slate-100 text-slate-600"];
  return <span className={`rounded px-1.5 py-0.5 font-medium ${tone}`}>{label}</span>;
}

function Column({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2 bg-white p-3">
      <div className="text-2xs font-semibold uppercase tracking-[0.08em] text-slate-500">
        {title}
      </div>
      {children}
    </div>
  );
}

function Bubble({ message, note }: { message: LoggedMessage; note?: string }) {
  return (
    <div
      className={`rounded-md border px-2.5 py-1.5 text-xs ${
        note ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-slate-50"
      }`}
    >
      <div className="mb-0.5 flex items-center gap-2">
        <span className="font-mono font-semibold text-slate-600">{message.role}</span>
        {note && <span className="text-amber-700">{note}</span>}
      </div>
      <div className="whitespace-pre-wrap break-words text-slate-800">
        {message.content || <span className="text-slate-400">(empty)</span>}
      </div>
      {message.tool_calls && message.tool_calls.length > 0 && (
        <pre className="mt-1 overflow-x-auto font-mono text-2xs text-slate-500">
          {JSON.stringify(message.tool_calls, null, 2)}
        </pre>
      )}
    </div>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-xs text-slate-400">{children}</p>;
}
