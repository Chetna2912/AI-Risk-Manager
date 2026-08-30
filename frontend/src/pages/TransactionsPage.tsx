import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { listTransactions } from "../lib/api";
import { Card, RiskBadge, Money, EmptyState, LoadingRows, Pill } from "../components/ui";

export default function TransactionsPage() {
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [riskBand, setRiskBand] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (!dataset || dataset.status !== "analyzed") return;
    setLoading(true);
    listTransactions({
      dataset_id: dataset.id,
      risk_band: riskBand || undefined,
      search: search || undefined,
      page,
      page_size: 25,
    }).then(setData).finally(() => setLoading(false));
  }, [dataset, riskBand, search, page]);

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to view transactions." /></div>;
  }

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Transactions</h1>
      <p className="mt-1 text-sm text-slate-500">{data?.total ?? "—"} transactions in {dataset.filename}</p>

      <div className="mt-5 flex items-center gap-3">
        <div className="relative flex-1 max-w-xs">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <input
            placeholder="Search transaction ID…"
            value={search}
            onChange={(e) => { setPage(1); setSearch(e.target.value); }}
            className="w-full rounded-lg border border-base-700 bg-base-850 py-2 pl-9 pr-3 text-sm text-slate-200 placeholder:text-slate-600 focus:border-accent focus:outline-none"
          />
        </div>
        <div className="flex gap-1.5">
          {["", "LOW", "MEDIUM", "HIGH", "CRITICAL"].map((b) => (
            <button
              key={b || "all"}
              onClick={() => { setPage(1); setRiskBand(b); }}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                riskBand === b ? "border-accent bg-accent/15 text-accent-bright" : "border-base-700 text-slate-400 hover:border-base-600"
              }`}
            >
              {b || "All"}
            </button>
          ))}
        </div>
      </div>

      <Card className="mt-5">
        {loading ? (
          <LoadingRows rows={8} />
        ) : !data?.items?.length ? (
          <EmptyState title="No transactions match these filters" body="Try clearing the search or risk-band filter." />
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-base-700 text-left text-xs uppercase tracking-wide text-slate-500">
                <th className="px-4 py-3 font-medium">Transaction</th>
                <th className="px-4 py-3 font-medium">Customer</th>
                <th className="px-4 py-3 font-medium">Amount</th>
                <th className="px-4 py-3 font-medium">Risk</th>
                <th className="px-4 py-3 font-medium">Score</th>
                <th className="px-4 py-3 font-medium">Action</th>
                <th className="px-4 py-3 font-medium">Cluster</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-base-700/60">
              {data.items.map((t: any) => (
                <tr
                  key={t.transaction_id}
                  onClick={() => navigate(`/transactions/${t.transaction_id}`)}
                  className="cursor-pointer transition hover:bg-base-800/50"
                >
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-300">{t.transaction_id}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-400">{t.customer_id}</td>
                  <td className="px-4 py-2.5"><Money value={t.amount} currency={t.currency} /></td>
                  <td className="px-4 py-2.5"><RiskBadge band={t.risk_band} /></td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-300">{t.risk_score?.toFixed(1)}</td>
                  <td className="px-4 py-2.5 text-xs text-slate-400">{t.recommended_action}</td>
                  <td className="px-4 py-2.5">{t.cluster_id ? <Pill tone="accent">{t.cluster_id}</Pill> : <span className="text-slate-700">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {data && data.total > data.page_size && (
        <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
          <span>Page {data.page} of {Math.ceil(data.total / data.page_size)}</span>
          <div className="flex gap-2">
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded-lg border border-base-700 px-3 py-1.5 disabled:opacity-30">Previous</button>
            <button disabled={page >= Math.ceil(data.total / data.page_size)} onClick={() => setPage((p) => p + 1)} className="rounded-lg border border-base-700 px-3 py-1.5 disabled:opacity-30">Next</button>
          </div>
        </div>
      )}
    </div>
  );
}
