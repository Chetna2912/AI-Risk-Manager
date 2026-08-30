import { useEffect, useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import { ArrowLeft, ShieldAlert, Link2, Clock } from "lucide-react";
import { useDataset } from "../lib/DatasetContext";
import { getTransaction } from "../lib/api";
import { Card, CardHeader, RiskBadge, Money, Pill, LoadingRows } from "../components/ui";

export default function TransactionDetailPage() {
  const { transactionId } = useParams();
  const { dataset } = useDataset();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    if (!dataset || !transactionId) return;
    getTransaction(transactionId, dataset.id).then(setData);
  }, [dataset, transactionId]);

  if (!data) return <div className="px-8 py-8"><LoadingRows rows={6} /></div>;

  const t = data.transaction;

  return (
    <div className="mx-auto max-w-5xl px-8 py-8">
      <button onClick={() => navigate(-1)} className="mb-4 flex items-center gap-1.5 text-xs text-slate-500 hover:text-slate-300">
        <ArrowLeft size={14} /> Back
      </button>

      <div className="flex items-start justify-between">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="font-mono text-lg font-semibold text-white">{t.transaction_id}</h1>
            <RiskBadge band={t.risk_band} />
          </div>
          <p className="mt-1 text-sm text-slate-500">
            {t.timestamp && new Date(t.timestamp).toLocaleString()} · <Money value={t.amount} currency={t.currency} /> · {t.recommended_action}
          </p>
        </div>
        <div className="text-right">
          <div className="text-xs text-slate-500">Risk Score</div>
          <div className="font-mono text-3xl font-bold text-white">{t.risk_score?.toFixed(1)}<span className="text-base text-slate-600">/100</span></div>
        </div>
      </div>

      <div className="mt-6 grid grid-cols-3 gap-5">
        <Card className="col-span-2">
          <CardHeader title="Top Risk Signals" subtitle="Ranked by contribution to the final risk score" />
          <div className="divide-y divide-base-700">
            {(t.top_reasons || []).length === 0 && (
              <div className="p-5 text-sm text-slate-500">No significant risk signals for this transaction.</div>
            )}
            {(t.top_reasons || []).map((r: any, i: number) => (
              <div key={i} className="flex items-start gap-3 p-4">
                <div className="mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full bg-base-700 font-mono text-[11px] text-slate-300">{i + 1}</div>
                <div className="flex-1">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-slate-200">{r.signal.replace(/_/g, " ")}</span>
                    <span className="font-mono text-xs text-risk-high">+{r.contribution}</span>
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">{r.evidence}</p>
                  <Pill tone="muted">{r.source}</Pill>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader title="Entity Details" />
            <div className="space-y-2 p-4 text-xs">
              <Row label="Customer" value={t.customer_id} />
              <Row label="Merchant" value={t.merchant_id} />
              <Row label="Device" value={t.device_id} />
              <Row label="IP Address" value={t.ip_address} />
              <Row label="Country / City" value={[t.country, t.city].filter(Boolean).join(" / ")} />
              <Row label="Payment status" value={t.payment_status} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Model Signals" />
            <div className="space-y-2 p-4 text-xs">
              <Row label="Fraud probability" value={t.fraud_probability != null ? `${(t.fraud_probability * 100).toFixed(1)}%` : "n/a (unsupervised)"} />
              <Row label="Anomaly score" value={t.anomaly_score != null ? t.anomaly_score.toFixed(1) : "—"} />
              <Row label="Rule score" value={t.rule_score != null ? t.rule_score.toFixed(1) : "—"} />
            </div>
          </Card>

          {data.policy_decision && (
            <Card>
              <CardHeader title="Policy Decision" />
              <div className="p-4 text-xs">
                <div className="mb-2 flex items-center gap-2">
                  <ShieldAlert size={14} className="text-accent-bright" />
                  <span className="font-mono font-semibold text-slate-200">{data.policy_decision.action}</span>
                  {data.policy_decision.requires_approval && <Pill tone="accent">Requires approval</Pill>}
                </div>
                <p className="text-slate-500">{data.policy_decision.reason}</p>
              </div>
            </Card>
          )}
        </div>
      </div>

      {data.cluster && (
        <Card className="mt-5">
          <CardHeader title="Cluster Membership" action={
            <Link to={`/clusters/${data.cluster.cluster_id}`} className="flex items-center gap-1 text-xs text-accent-bright hover:underline">
              <Link2 size={12} /> View cluster
            </Link>
          } />
          <div className="grid grid-cols-4 gap-4 p-4 text-xs">
            <Row label="Cluster ID" value={data.cluster.cluster_id} />
            <Row label="Customers involved" value={String(data.cluster.num_customers)} />
            <Row label="Fraud rate" value={`${(data.cluster.fraud_rate * 100).toFixed(1)}%`} />
            <Row label="Exposure" value={`$${data.cluster.potential_exposure.toLocaleString()}`} />
          </div>
        </Card>
      )}

      <Card className="mt-5">
        <CardHeader title="Triggered Rules" subtitle="Transparent, deterministic rule evaluations" />
        <div className="divide-y divide-base-700">
          {(t.triggered_rules || []).length === 0 && <div className="p-4 text-sm text-slate-500">No rules triggered.</div>}
          {(t.triggered_rules || []).map((r: any) => (
            <div key={r.rule_id} className="flex items-center justify-between p-3 text-xs">
              <div>
                <span className="font-mono text-slate-500">{r.rule_id}</span>
                <span className="ml-2 text-slate-300">{r.rule_name.replace(/_/g, " ")}</span>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-slate-500">{r.evidence}</span>
                <Pill>{r.severity}</Pill>
              </div>
            </div>
          ))}
        </div>
      </Card>

      {data.audit_trail?.length > 0 && (
        <Card className="mt-5">
          <CardHeader title="Decision History" subtitle="Immutable audit trail for this transaction" />
          <div className="divide-y divide-base-700">
            {data.audit_trail.map((e: any, i: number) => (
              <div key={i} className="flex items-center gap-3 p-3 text-xs">
                <Clock size={12} className="text-slate-600" />
                <span className="font-mono text-slate-500">{new Date(e.timestamp).toLocaleString()}</span>
                <span className="font-medium text-slate-300">{e.event_type}</span>
                {e.reason && <span className="text-slate-500">— {e.reason}</span>}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: any }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-slate-500">{label}</span>
      <span className="truncate font-mono text-slate-300">{value || "—"}</span>
    </div>
  );
}
