import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check, X, ArrowUpCircle } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { listReviewCases, approveCase, rejectCase, overrideCase } from "../lib/api";
import { Card, EmptyState, LoadingRows, Pill, Money } from "../components/ui";

const STATUS_TABS = ["open", "approved", "rejected", "escalated"];

export default function ReviewPage() {
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [cases, setCases] = useState<any[]>([]);
  const [status, setStatus] = useState("open");
  const [loading, setLoading] = useState(false);
  const [actioningId, setActioningId] = useState<string | null>(null);
  const [reasonPrompt, setReasonPrompt] = useState<{ caseId: string; kind: "reject" | "override" } | null>(null);
  const [reasonText, setReasonText] = useState("");

  function load() {
    if (!dataset) return;
    setLoading(true);
    listReviewCases(dataset.id, status).then((r) => setCases(r.items || [])).finally(() => setLoading(false));
  }

  useEffect(load, [dataset, status]);

  async function handleApprove(caseId: string) {
    setActioningId(caseId);
    try {
      await approveCase(caseId, { analyst: "analyst_1" });
      load();
    } finally {
      setActioningId(null);
    }
  }

  async function submitReasonAction() {
    if (!reasonPrompt || !reasonText.trim()) return;
    setActioningId(reasonPrompt.caseId);
    try {
      const fn = reasonPrompt.kind === "reject" ? rejectCase : overrideCase;
      await fn(reasonPrompt.caseId, { analyst: "analyst_1", reason: reasonText });
      setReasonPrompt(null);
      setReasonText("");
      load();
    } finally {
      setActioningId(null);
    }
  }

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to populate the review queue." /></div>;
  }

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Risk Operations Queue</h1>
      <p className="mt-1 text-sm text-slate-500">High-impact or high-risk transactions requiring human review before action is executed.</p>

      <div className="mt-5 flex gap-1.5">
        {STATUS_TABS.map((s) => (
          <button key={s} onClick={() => setStatus(s)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition ${
              status === s ? "border-accent bg-accent/15 text-accent-bright" : "border-base-700 text-slate-400 hover:border-base-600"
            }`}>
            {s}
          </button>
        ))}
      </div>

      <Card className="mt-5">
        {loading ? <LoadingRows rows={6} /> : cases.length === 0 ? (
          <EmptyState title={`No ${status} cases`} body="Nothing here right now." />
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-base-700 text-left text-xs uppercase text-slate-500">
                <th className="px-4 py-2.5 font-medium">Case</th>
                <th className="px-4 py-2.5 font-medium">Transaction</th>
                <th className="px-4 py-2.5 font-medium">Risk</th>
                <th className="px-4 py-2.5 font-medium">Amount</th>
                <th className="px-4 py-2.5 font-medium">Reason</th>
                <th className="px-4 py-2.5 font-medium">Action</th>
                {status === "open" && <th className="px-4 py-2.5 font-medium">Decide</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-base-700/60">
              {cases.map((c) => (
                <tr key={c.id} className="text-xs">
                  <td className="px-4 py-2.5 font-mono text-slate-500">{c.id.slice(0, 8)}</td>
                  <td className="px-4 py-2.5 cursor-pointer font-mono text-accent-bright hover:underline" onClick={() => navigate(`/transactions/${c.transaction_id}`)}>{c.transaction_id}</td>
                  <td className="px-4 py-2.5 font-mono">{c.risk_score?.toFixed(1)}</td>
                  <td className="px-4 py-2.5"><Money value={c.amount} /></td>
                  <td className="max-w-xs px-4 py-2.5 truncate text-slate-400">{c.risk_reason || "—"}</td>
                  <td className="px-4 py-2.5"><Pill tone="accent">{c.recommended_action}</Pill></td>
                  {status === "open" && (
                    <td className="px-4 py-2.5">
                      <div className="flex gap-1.5">
                        <button disabled={actioningId === c.id} onClick={() => handleApprove(c.id)}
                          className="flex items-center gap-1 rounded-md bg-risk-low/15 px-2 py-1 text-risk-low hover:bg-risk-low/25 disabled:opacity-40">
                          <Check size={12} /> Approve
                        </button>
                        <button disabled={actioningId === c.id} onClick={() => setReasonPrompt({ caseId: c.id, kind: "reject" })}
                          className="flex items-center gap-1 rounded-md bg-risk-critical/15 px-2 py-1 text-risk-critical hover:bg-risk-critical/25 disabled:opacity-40">
                          <X size={12} /> Reject
                        </button>
                        <button disabled={actioningId === c.id} onClick={() => setReasonPrompt({ caseId: c.id, kind: "override" })}
                          className="flex items-center gap-1 rounded-md bg-base-700 px-2 py-1 text-slate-300 hover:bg-base-600 disabled:opacity-40">
                          <ArrowUpCircle size={12} /> Override
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {reasonPrompt && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={() => setReasonPrompt(null)}>
          <div onClick={(e) => e.stopPropagation()} className="w-full max-w-md rounded-xl border border-base-700 bg-base-900 p-5">
            <h3 className="text-sm font-semibold text-white capitalize">{reasonPrompt.kind} this case</h3>
            <p className="mt-1 text-xs text-slate-500">A reason is required for this action and will be recorded in the audit trail.</p>
            <textarea
              value={reasonText}
              onChange={(e) => setReasonText(e.target.value)}
              rows={3}
              placeholder="Explain the reasoning…"
              className="mt-3 w-full rounded-lg border border-base-700 bg-base-850 p-2.5 text-sm text-slate-200 focus:border-accent focus:outline-none"
            />
            <div className="mt-3 flex justify-end gap-2">
              <button onClick={() => setReasonPrompt(null)} className="rounded-lg border border-base-700 px-3 py-1.5 text-xs text-slate-400">Cancel</button>
              <button onClick={submitReasonAction} disabled={!reasonText.trim()} className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40">Confirm</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
