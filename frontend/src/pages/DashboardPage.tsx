import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from "recharts";
import { useDataset } from "../lib/DatasetContext";
import { getExposure, listSpikes, listTransactions } from "../lib/api";
import { Card, CardHeader, StatTile, EmptyState, LoadingRows } from "../components/ui";

const BAND_COLORS: Record<string, string> = { LOW: "#2dd4bf", MEDIUM: "#fbbf24", HIGH: "#fb923c", CRITICAL: "#f87171" };

export default function DashboardPage() {
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [exposure, setExposure] = useState<any>(null);
  const [spikes, setSpikes] = useState<any[]>([]);
  const [bandDist, setBandDist] = useState<{ name: string; value: number }[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!dataset || dataset.status !== "analyzed") return;
    setLoading(true);
    setLoadError(null);
    Promise.all([
      getExposure(dataset.id),
      listSpikes(dataset.id),
    ]).then(async ([exp, spk]) => {
      setExposure(exp);
      setSpikes((spk.items || []).slice(0, 5));

      // pull band distribution across all bands via 4 lightweight count queries
      const bands = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
      const counts = await Promise.all(
        bands.map((b) => listTransactions({ dataset_id: dataset.id, risk_band: b, page_size: 1 }).then((r) => r.total ?? 0))
      );
      setBandDist(bands.map((name, i) => ({ name, value: counts[i] })));
    }).catch((e) => {
      console.error("Dashboard failed to load:", e);
      setLoadError(
        e?.response?.data?.detail
          ? String(e.response.data.detail)
          : e?.message || "Failed to load dashboard data. Is the backend running?"
      );
    }).finally(() => setLoading(false));
  }, [dataset]);

  if (!dataset) {
  return (
    <div className="flex min-h-[80vh] items-center justify-center px-8">
      <div className="text-center">
        <h1 className="text-lg font-semibold text-white">Welcome to AI Risk Sentinel</h1>
        <p className="mx-auto mt-2 max-w-sm text-sm text-slate-500">
          Generate a synthetic demo dataset or upload your own transactions to see the risk dashboard.
        </p>
        <button
          onClick={() => navigate("/upload")}
          className="mx-auto mt-5 flex items-center gap-2 rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-bright"
        >
          Get Started <ArrowRight size={14} />
        </button>
      </div>
    </div>
  );
}

  if (dataset.status !== "analyzed") {
  return (
    <div className="flex min-h-[80vh] items-center justify-center px-8">
      <div className="text-center">
        <h1 className="text-lg font-semibold text-white">Almost there</h1>
        <p className="mx-auto mt-2 max-w-sm text-sm text-slate-500">
          "{dataset.filename}" is loaded but hasn't been analyzed yet. Run analysis to see risk scores, spikes, clusters, and exposure figures.
        </p>
        <button
          onClick={() => navigate("/upload")}
          className="mx-auto mt-5 flex items-center gap-2 rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-bright"
        >
          Go to Upload / Analyze <ArrowRight size={14} />
        </button>
      </div>
    </div>
  );
}

  return (
    <div className="px-8 py-8">
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-white">Executive Dashboard</h1>
          <p className="mt-0.5 text-sm text-slate-500">{dataset.filename} · {dataset.num_records.toLocaleString()} transactions · {dataset.analysis_mode} mode</p>
        </div>
      </div>

      {loading && <LoadingRows rows={4} />}

      {loadError && (
        <div className="rounded-lg border border-risk-critical/40 bg-risk-critical/10 px-4 py-3 text-sm text-risk-critical">
          {loadError}
        </div>
      )}

      {exposure && !exposure.message && (
        <>
          <div className="grid grid-cols-4 gap-4">
            <StatTile label="Total Transaction Value" value={`$${exposure.total_transaction_value.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} sub={`${exposure.total_transactions.toLocaleString()} transactions`} />
            <StatTile label="Potential Fraud Exposure" value={`$${exposure.potential_fraud_exposure.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} tone="danger" sub={`${(exposure.fraud_rate * 100).toFixed(1)}% fraud rate`} />
            <StatTile label="Estimated Prevented Loss" value={`$${exposure.estimated_prevented_loss.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} tone="success" sub="Detected & flagged fraud value" />
            <StatTile label="Missed Fraud Value" value={`$${exposure.missed_fraud_value.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} tone="warning" sub="Fraud below risk threshold" />
          </div>

          <div className="mt-4 grid grid-cols-4 gap-4">
            <StatTile label="Open Review Cases" value={String(exposure.open_review_cases)} />
            <StatTile label="High-Risk Transactions" value={String(exposure.high_risk_transaction_count)} />
            <StatTile label="Active Fraud Spikes" value={String(spikes.length)} tone={spikes.length > 0 ? "danger" : "default"} />
            <StatTile label="Blocked Legitimate Value" value={`$${exposure.blocked_legitimate_value.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} />
          </div>

          <p className="mt-2 text-[11px] text-slate-600">Definition used: {exposure.definition_used}</p>

          <div className="mt-6 grid grid-cols-3 gap-5">
            <Card className="col-span-1">
              <CardHeader title="Risk Score Distribution" subtitle="Transactions by risk band" />
              <div className="p-5">
                <ResponsiveContainer width="100%" height={220}>
                  <PieChart>
                    <Pie data={bandDist} dataKey="value" nameKey="name" innerRadius={50} outerRadius={80} paddingAngle={2}>
                      {bandDist.map((d) => <Cell key={d.name} fill={BAND_COLORS[d.name]} />)}
                    </Pie>
                    <Tooltip contentStyle={{ background: "#131a29", border: "1px solid #1c2536", borderRadius: 8, fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="mt-2 flex flex-wrap justify-center gap-3 text-xs">
                  {bandDist.map((d) => (
                    <div key={d.name} className="flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-full" style={{ background: BAND_COLORS[d.name] }} />
                      <span className="text-slate-400">{d.name}</span>
                      <span className="font-mono text-slate-200">{d.value}</span>
                    </div>
                  ))}
                </div>
              </div>
            </Card>

            <Card className="col-span-2">
              <CardHeader
                title="Active Risk Spikes"
                subtitle="Statistically significant fraud-rate increases vs. rolling baseline"
                action={<button onClick={() => navigate("/spikes")} className="text-xs text-accent-bright hover:underline">View all →</button>}
              />
              <div className="divide-y divide-base-700">
                {spikes.length === 0 && (
                  <div className="p-5 text-sm text-slate-500">No statistically significant fraud spikes detected in this dataset.</div>
                )}
                {spikes.map((s) => (
                  <div key={s.spike_id} className="flex items-start gap-3 p-4">
                    <AlertTriangle size={16} className="mt-0.5 flex-shrink-0 text-risk-high" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-xs font-mono text-slate-500">
                        <span>{s.spike_id}</span>
                        <span className="rounded bg-base-700 px-1.5 py-0.5 uppercase">{s.severity}</span>
                      </div>
                      <p className="mt-1 text-sm text-slate-300">{s.narrative}</p>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
