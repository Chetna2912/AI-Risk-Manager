import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Network } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { listClusters } from "../lib/api";
import { Card, EmptyState, LoadingRows, Pill } from "../components/ui";

const CONFIDENCE_COLOR: Record<string, string> = { high: "text-risk-critical", medium: "text-risk-high", low: "text-risk-medium" };

export default function ClustersPage() {
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [clusters, setClusters] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!dataset || dataset.status !== "analyzed") return;
    setLoading(true);
    listClusters(dataset.id).then((r) => setClusters(r.items || [])).finally(() => setLoading(false));
  }, [dataset]);

  if (!dataset || dataset.status !== "analyzed") {
    return <div className="px-8 py-10"><EmptyState title="No analyzed dataset" body="Generate or upload data and run analysis to detect coordinated fraud clusters." /></div>;
  }

  return (
    <div className="px-8 py-8">
      <h1 className="text-xl font-semibold text-white">Fraud Clusters</h1>
      <p className="mt-1 text-sm text-slate-500">Coordinated entities (shared device / IP / card) surfaced via connected-components graph analysis.</p>

      {loading && <LoadingRows rows={4} />}
      {!loading && clusters.length === 0 && (
        <EmptyState className="mt-6" title="No fraud clusters detected" body="No group of 3+ customer accounts sharing an entity crossed the suspicious-rate threshold in this dataset." />
      )}

      <div className="mt-5 grid grid-cols-2 gap-4">
        {clusters.map((c) => (
          <Card key={c.cluster_id} className="cursor-pointer transition hover:border-accent/40" >
            <div onClick={() => navigate(`/clusters/${c.cluster_id}`)} className="p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Network size={16} className="text-accent-bright" />
                  <span className="font-mono text-sm font-semibold text-slate-200">{c.cluster_id}</span>
                </div>
                <span className={`text-xs font-semibold uppercase ${CONFIDENCE_COLOR[c.confidence]}`}>{c.confidence} confidence</span>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {c.entity_types.map((e: string) => <Pill key={e}>{e}</Pill>)}
              </div>
              <div className="mt-4 grid grid-cols-4 gap-3 text-xs">
                <Stat label="Customers" value={String(c.num_customers)} />
                <Stat label="Transactions" value={String(c.num_transactions)} />
                <Stat label="Fraud rate" value={`${(c.fraud_rate * 100).toFixed(0)}%`} />
                <Stat label="Exposure" value={`$${c.potential_exposure.toLocaleString(undefined, { maximumFractionDigits: 0 })}`} />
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
