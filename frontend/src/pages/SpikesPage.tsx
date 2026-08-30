import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { listSpikes } from "../lib/api";
import { Card, EmptyState, LoadingRows, Pill, SeverityDot } from "../components/ui";

export default function SpikesPage() {
  const { dataset } = useDataset();
  const [spikes, setSpikes] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!dataset || dataset.status !== "analyzed") return;
    setLoading(true);
    listSpikes(dataset.id).then((r) => setSpikes(r.items || [])).finally(() => setLoading(false));
  }, [dataset]);

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to detect fraud spikes." /></div>;
  }

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Fraud Spike Detection</h1>
      <p className="mt-1 text-sm text-slate-500">
        Statistically significant increases in fraud/high-risk rate vs. a rolling baseline, tested with a two-proportion z-test.
      </p>

      {loading && <LoadingRows rows={4} />}

      {!loading && spikes.length === 0 && (
        <EmptyState
          className="mt-6"
          title="No statistically significant spikes detected"
          body="This means the recent-window fraud rate is not meaningfully higher than the rolling baseline, or there isn't enough recent data volume for a reliable test."
        />
      )}

      <div className="mt-5 space-y-4">
        {spikes.map((s) => (
          <Card key={s.spike_id}>
            <div className="flex items-start gap-4 p-5">
              <div className="mt-1 flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full bg-risk-high/10">
                <AlertTriangle size={18} className="text-risk-high" />
              </div>
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-sm font-semibold text-slate-200">{s.spike_id}</span>
                  <Pill>{s.dimension}: {s.dimension_value}</Pill>
                  <span className="flex items-center gap-1.5 text-xs text-slate-500"><SeverityDot severity={s.severity} /> {s.severity}</span>
                </div>
                <p className="mt-2 text-sm text-slate-300">{s.narrative}</p>
                <div className="mt-3 grid grid-cols-4 gap-4 text-xs">
                  <Stat label="Baseline rate" value={`${(s.baseline_rate * 100).toFixed(2)}%`} />
                  <Stat label="Current rate" value={`${(s.current_rate * 100).toFixed(2)}%`} />
                  <Stat label="Increase" value={`+${s.pct_increase}%`} />
                  <Stat label="Confidence" value={`${(s.confidence * 100).toFixed(1)}%`} />
                </div>
                {s.dominant_signals?.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {s.dominant_signals.map((sig: any, i: number) => (
                      <Pill key={i} tone="accent">
                        {sig.signal}{sig.pct_of_suspicious_transactions ? ` — ${sig.pct_of_suspicious_transactions}%` : ""}
                        {sig.exposure ? ` — $${sig.exposure.toLocaleString()}` : ""}
                      </Pill>
                    ))}
                  </div>
                )}
              </div>
              <div className="text-right">
                <div className="text-xs text-slate-500">Exposure</div>
                <div className="font-mono text-lg font-semibold text-risk-critical">${s.exposure.toLocaleString()}</div>
                <div className="mt-1 text-xs text-slate-500">{s.affected_transaction_count} txns</div>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-slate-500">{label}</div>
      <div className="mt-0.5 font-mono text-slate-200">{value}</div>
    </div>
  );
}
