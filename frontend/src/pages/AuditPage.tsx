import { useEffect, useState } from "react";
import { FileClock } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { getAudit } from "../lib/api";
import { Card, EmptyState, LoadingRows, Pill } from "../components/ui";

const EVENT_COLORS: Record<string, string> = {
  UPLOAD_CREATED: "text-accent-bright", DATA_VALIDATED: "text-accent-bright",
  FEATURES_GENERATED: "text-accent-bright", MODEL_EXECUTED: "text-risk-medium",
  RISK_CALCULATED: "text-risk-medium", SPIKE_DETECTED: "text-risk-high",
  CLUSTER_CREATED: "text-risk-high", REVIEW_CREATED: "text-risk-high",
  ACTION_APPROVED: "text-risk-low", ACTION_REJECTED: "text-risk-critical",
  ACTION_EXECUTED: "text-risk-low", OUTCOME_RECORDED: "text-slate-400",
  AI_EXPLANATION_GENERATED: "text-accent-bright",
};

export default function AuditPage() {
  const { dataset } = useDataset();
  const [events, setEvents] = useState<any[]>([]);
  const [eventType, setEventType] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!dataset) return;
    setLoading(true);
    getAudit({ dataset_id: dataset.id, event_type: eventType || undefined, limit: 300 })
      .then((r) => setEvents(r.items || [])).finally(() => setLoading(false));
  }, [dataset, eventType]);

  const eventTypes = Array.from(new Set(events.map((e) => e.event_type)));

  if (!dataset) {
    return <div className="px-8 py-10"><EmptyState title="No dataset loaded" body="Audit events are tied to a specific dataset." /></div>;
  }

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Audit Trail</h1>
      <p className="mt-1 text-sm text-slate-500">Immutable, append-only log of every pipeline stage, model run, policy decision, and human action.</p>

      {eventTypes.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          <button onClick={() => setEventType("")} className={`rounded-lg border px-2.5 py-1 text-[11px] font-mono ${!eventType ? "border-accent bg-accent/15 text-accent-bright" : "border-base-700 text-slate-500"}`}>All</button>
          {eventTypes.map((t) => (
            <button key={t} onClick={() => setEventType(t)} className={`rounded-lg border px-2.5 py-1 text-[11px] font-mono ${eventType === t ? "border-accent bg-accent/15 text-accent-bright" : "border-base-700 text-slate-500"}`}>{t}</button>
          ))}
        </div>
      )}

      <Card className="mt-5">
        {loading ? <LoadingRows rows={8} /> : events.length === 0 ? (
          <EmptyState title="No audit events" body="Run analysis to generate an audit trail." />
        ) : (
          <div className="max-h-[70vh] divide-y divide-base-700/60 overflow-y-auto">
            {events.map((e) => (
              <div key={e.id} className="flex items-start gap-3 px-4 py-3 text-xs">
                <FileClock size={13} className="mt-0.5 flex-shrink-0 text-slate-600" />
                <span className="w-40 flex-shrink-0 font-mono text-slate-500">{new Date(e.timestamp).toLocaleString()}</span>
                <span className={`w-44 flex-shrink-0 font-mono font-medium ${EVENT_COLORS[e.event_type] || "text-slate-300"}`}>{e.event_type}</span>
                <span className="w-32 flex-shrink-0 truncate font-mono text-slate-600">{e.entity_id || "—"}</span>
                <span className="flex-1 truncate text-slate-400">{e.reason || (e.decision ? `Decision: ${e.decision}` : "—")}</span>
                {e.actor !== "system" && <Pill tone="accent">{e.actor}</Pill>}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
