import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { getCluster } from "../lib/api";
import { Card, CardHeader, Pill, LoadingRows, Money } from "../components/ui";

export default function ClusterDetailPage() {
  const { clusterId } = useParams();
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    if (!dataset || !clusterId) return;
    getCluster(clusterId, dataset.id).then(setData);
  }, [dataset, clusterId]);

  if (!data) return <div className="px-8 py-8"><LoadingRows rows={6} /></div>;

  return (
    <div className="mx-auto max-w-4xl px-8 py-8">
      <button onClick={() => navigate(-1)} className="mb-4 flex items-center gap-1.5 text-xs text-slate-500 hover:text-slate-300">
        <ArrowLeft size={14} /> Back
      </button>

      <div className="flex items-center gap-3">
        <h1 className="font-mono text-lg font-semibold text-white">{data.cluster_id}</h1>
        <Pill tone="accent">{data.confidence} confidence</Pill>
      </div>

      <div className="mt-5 grid grid-cols-4 gap-4">
        <Card className="p-4"><div className="text-xs text-slate-500">Customers</div><div className="mt-1 font-mono text-xl text-white">{data.num_customers}</div></Card>
        <Card className="p-4"><div className="text-xs text-slate-500">Transactions</div><div className="mt-1 font-mono text-xl text-white">{data.num_transactions}</div></Card>
        <Card className="p-4"><div className="text-xs text-slate-500">Fraud rate</div><div className="mt-1 font-mono text-xl text-risk-critical">{(data.fraud_rate * 100).toFixed(1)}%</div></Card>
        <Card className="p-4"><div className="text-xs text-slate-500">Exposure</div><div className="mt-1 font-mono text-xl text-white">${data.potential_exposure.toLocaleString()}</div></Card>
      </div>

      <Card className="mt-5">
        <CardHeader title="Connected Entities" subtitle="Shared entities linking this cluster's accounts" />
        <div className="space-y-3 p-5">
          {Object.entries(data.connected_entities || {}).map(([type, values]: [string, any]) => (
            <div key={type}>
              <div className="mb-1.5 text-xs uppercase tracking-wide text-slate-500">{type.replace(/_/g, " ")}</div>
              <div className="flex flex-wrap gap-1.5">
                {values.map((v: string) => <Pill key={v}>{v}</Pill>)}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card className="mt-5">
        <CardHeader title="Member Transactions" subtitle="Highest-risk transactions in this cluster" />
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-base-700 text-left text-xs uppercase text-slate-500">
              <th className="px-4 py-2.5 font-medium">Transaction</th>
              <th className="px-4 py-2.5 font-medium">Amount</th>
              <th className="px-4 py-2.5 font-medium">Risk Score</th>
              <th className="px-4 py-2.5 font-medium">Fraud?</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-base-700/60">
            {data.member_transactions.map((t: any) => (
              <tr key={t.transaction_id} onClick={() => navigate(`/transactions/${t.transaction_id}`)} className="cursor-pointer hover:bg-base-800/50">
                <td className="px-4 py-2 font-mono text-xs text-slate-300">{t.transaction_id}</td>
                <td className="px-4 py-2"><Money value={t.amount} /></td>
                <td className="px-4 py-2 font-mono text-xs">{t.risk_score?.toFixed(1)}</td>
                <td className="px-4 py-2 text-xs">{t.is_fraud === 1 ? <span className="text-risk-critical">Confirmed</span> : t.is_fraud === 0 ? <span className="text-slate-500">No</span> : <span className="text-slate-600">Unknown</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
