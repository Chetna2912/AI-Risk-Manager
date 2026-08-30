import { useState, useRef, useEffect } from "react";
import { Send, Bot, User, Loader2 } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { queryInvestigator } from "../lib/api";
import { EmptyState, Pill } from "../components/ui";

const SUGGESTED = [
  "What are the major contributors to the current fraud spike?",
  "Which cluster has the highest exposure?",
  "How many fraud spikes were detected?",
  "What is the model's recall on the held-out test set?",
];

type Msg = { role: "user" | "assistant"; text: string; toolCalls?: any[] };

export default function InvestigatorPage() {
  const { dataset } = useDataset();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  async function send(question: string) {
    if (!dataset || !question.trim()) return;
    setMessages((m) => [...m, { role: "user", text: question }]);
    setInput("");
    setBusy(true);
    try {
      const res = await queryInvestigator(dataset.id, question);
      setMessages((m) => [...m, { role: "assistant", text: res.answer, toolCalls: res.tool_calls }]);
    } catch (e: any) {
      setMessages((m) => [...m, { role: "assistant", text: "I ran into an error answering that question. " + (e?.response?.data?.detail || "") }]);
    } finally {
      setBusy(false);
    }
  }

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to ask the AI Risk Investigator questions." /></div>;
  }

  return (
    <div className="mx-auto flex h-screen max-w-3xl flex-col px-8 py-8">
      <div>
        <h1 className="text-xl font-semibold text-white">AI Risk Investigator</h1>
        <p className="mt-1 text-sm text-slate-500">Read-only analysis assistant. Answers are grounded in this dataset's actual computed results — it cannot block or approve transactions.</p>
      </div>

      <div className="mt-5 flex-1 overflow-y-auto rounded-xl border border-base-700 bg-base-850/40 p-5">
        {messages.length === 0 && (
          <div className="flex h-full flex-col items-center justify-center gap-4">
            <Bot size={32} className="text-slate-600" />
            <div className="text-sm text-slate-500">Ask about spikes, clusters, model metrics, or specific transactions.</div>
            <div className="flex flex-wrap justify-center gap-2">
              {SUGGESTED.map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-full border border-base-700 px-3 py-1.5 text-xs text-slate-400 hover:border-accent/40 hover:text-slate-200">
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-4">
          {messages.map((m, i) => (
            <div key={i} className={`flex gap-3 ${m.role === "user" ? "justify-end" : ""}`}>
              {m.role === "assistant" && (
                <div className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-accent/15">
                  <Bot size={14} className="text-accent-bright" />
                </div>
              )}
              <div className={`max-w-lg rounded-xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-accent text-white" : "bg-base-800 text-slate-200"}`}>
                <p className="whitespace-pre-wrap">{m.text}</p>
                {(m.toolCalls?.length ?? 0) > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {m.toolCalls!.map((tc: any, j: number) => <Pill key={j} tone="muted">{tc.tool || tc.name || tc}</Pill>)}
                  </div>
                )}
              </div>
              {m.role === "user" && (
                <div className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-base-700">
                  <User size={14} className="text-slate-400" />
                </div>
              )}
            </div>
          ))}
          {busy && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Loader2 size={14} className="animate-spin" /> Investigating…
            </div>
          )}
        </div>
        <div ref={bottomRef} />
      </div>

      <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="mt-3 flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about fraud spikes, clusters, or transactions…"
          className="flex-1 rounded-lg border border-base-700 bg-base-850 px-4 py-2.5 text-sm text-slate-200 placeholder:text-slate-600 focus:border-accent focus:outline-none"
        />
        <button type="submit" disabled={busy || !input.trim()} className="flex items-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white disabled:opacity-40">
          <Send size={14} />
        </button>
      </form>
    </div>
  );
}
