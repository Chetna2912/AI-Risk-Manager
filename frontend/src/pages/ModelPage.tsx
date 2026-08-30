import { useEffect, useState } from "react";
import { useDataset } from "../lib/DatasetContext";
import { getModelMetrics, getModelThresholds } from "../lib/api";
import { Card, CardHeader, EmptyState, LoadingRows, StatTile } from "../components/ui";
import { Tooltip, ResponsiveContainer, CartesianGrid, Line, LineChart, Legend, XAxis, YAxis } from "recharts";

export default function ModelPage() {
  const { dataset } = useDataset();
  const [metrics, setMetrics] = useState<any>(null);
  const [thresholds, setThresholds] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!dataset || dataset.status !== "analyzed") return;
    setLoading(true);
    Promise.all([getModelMetrics(dataset.id), getModelThresholds(dataset.id)])
      .then(([m, t]) => { setMetrics(m); setThresholds(t); })
      .finally(() => setLoading(false));
  }, [dataset]);

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to view model evaluation." /></div>;
  }

  if (loading) return <div className="px-8 py-8"><LoadingRows rows={6} /></div>;

  if (!metrics?.available) {
    return (
      <div className="px-8 py-10">
        <EmptyState
          title="Unsupervised mode — no held-out metrics available"
          body={metrics?.message || "This dataset has no ground-truth fraud labels, so supervised precision/recall/F1 cannot be honestly calculated. Risk scoring relies on anomaly detection and rule signals instead."}
        />
      </div>
    );
  }

  const cm = metrics.metrics.confusion_matrix;

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Model Evaluation</h1>
      <p className="mt-1 text-sm text-slate-500">
        {metrics.model_type} · trained {new Date(metrics.trained_at).toLocaleString()} · {metrics.feature_columns?.length} features
      </p>
      <div className="mt-1 inline-block rounded-md bg-accent/15 px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-accent-bright">
        Held-Out Test Results
      </div>

      <div className="mt-5 grid grid-cols-4 gap-4">
        <StatTile label="Train / Val / Test" value={`${metrics.train_rows} / ${metrics.val_rows} / ${metrics.test_rows}`} />
        <StatTile label="Precision" value={metrics.metrics.precision.toFixed(3)} />
        <StatTile label="Recall" value={metrics.metrics.recall.toFixed(3)} />
        <StatTile label="F1 Score" value={metrics.metrics.f1.toFixed(3)} />
      </div>

      <div className="mt-4 grid grid-cols-4 gap-4">
        <StatTile label="ROC-AUC" value={metrics.metrics.roc_auc?.toFixed(3) ?? "n/a"} />
        <StatTile label="PR-AUC" value={metrics.metrics.pr_auc?.toFixed(3) ?? "n/a"} />
        <StatTile label="False Positive Rate" value={metrics.metrics.false_positive_rate != null ? (metrics.metrics.false_positive_rate * 100).toFixed(1) + "%" : "n/a"} tone="warning" />
        <StatTile label="False Negative Rate" value={metrics.metrics.false_negative_rate != null ? (metrics.metrics.false_negative_rate * 100).toFixed(1) + "%" : "n/a"} tone="danger" />
      </div>

      <div className="mt-6 grid grid-cols-2 gap-5">
        <Card>
          <CardHeader title="Confusion Matrix" subtitle="Held-out test set" />
          <div className="grid grid-cols-2 gap-2 p-5 text-center text-sm">
            <div className="rounded-lg bg-risk-low/10 p-4"><div className="text-2xl font-mono font-bold text-risk-low">{cm.tn}</div><div className="text-xs text-slate-500">True Negative</div></div>
            <div className="rounded-lg bg-risk-high/10 p-4"><div className="text-2xl font-mono font-bold text-risk-high">{cm.fp}</div><div className="text-xs text-slate-500">False Positive</div></div>
            <div className="rounded-lg bg-risk-critical/10 p-4"><div className="text-2xl font-mono font-bold text-risk-critical">{cm.fn}</div><div className="text-xs text-slate-500">False Negative</div></div>
            <div className="rounded-lg bg-accent/10 p-4"><div className="text-2xl font-mono font-bold text-accent-bright">{cm.tp}</div><div className="text-xs text-slate-500">True Positive</div></div>
          </div>
        </Card>

        {thresholds?.results?.length > 0 && (
          <Card>
            <CardHeader title="Threshold Sweep" subtitle={`Recommended: ${thresholds.recommended_threshold}`} />
            <div className="p-5">
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={thresholds.results}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2536" />
                  <XAxis dataKey="threshold" stroke="#4a5872" fontSize={11} />
                  <YAxis stroke="#4a5872" fontSize={11} />
                  <Tooltip contentStyle={{ background: "#131a29", border: "1px solid #1c2536", borderRadius: 8, fontSize: 12 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="precision" stroke="#5b8def" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="recall" stroke="#fbbf24" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        )}
      </div>

      {thresholds?.results?.length > 0 && (
        <Card className="mt-5">
          <CardHeader title="Cost-Sensitive Threshold Analysis" subtitle={thresholds.recommendation_reason} />
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-base-700 text-left uppercase text-slate-500">
                <th className="px-4 py-2.5">Threshold</th>
                <th className="px-4 py-2.5">Precision</th>
                <th className="px-4 py-2.5">Recall</th>
                <th className="px-4 py-2.5">Fraud Captured</th>
                <th className="px-4 py-2.5">Legit Blocked</th>
                <th className="px-4 py-2.5">FP Cost</th>
                <th className="px-4 py-2.5">Net Benefit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-base-700/60">
              {thresholds.results.map((r: any) => (
                <tr key={r.threshold} className={r.threshold === thresholds.recommended_threshold ? "bg-accent/5" : ""}>
                  <td className="px-4 py-2 font-mono">{r.threshold}{r.threshold === thresholds.recommended_threshold && <span className="ml-1.5 text-accent-bright">★</span>}</td>
                  <td className="px-4 py-2 font-mono">{r.precision.toFixed(2)}</td>
                  <td className="px-4 py-2 font-mono">{r.recall.toFixed(2)}</td>
                  <td className="px-4 py-2 font-mono">${r.fraud_captured_value.toLocaleString()}</td>
                  <td className="px-4 py-2 font-mono">${r.legitimate_blocked_value.toLocaleString()}</td>
                  <td className="px-4 py-2 font-mono">${r.false_positive_cost.toLocaleString()}</td>
                  <td className="px-4 py-2 font-mono font-semibold text-risk-low">${r.net_benefit.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
