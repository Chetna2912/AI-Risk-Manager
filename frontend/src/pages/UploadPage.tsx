import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Sparkles, UploadCloud, Loader2 } from "lucide-react";
import { generateDataset, uploadDataset, analyzeDataset, getQuality, getDataset, API_BASE } from "../lib/api";
import { useDataset } from "../lib/DatasetContext";
import { Card, CardHeader } from "../components/ui";

function extractErrorMessage(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d: any) => d?.msg || JSON.stringify(d)).join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  if (e?.message) return String(e.message);
  return fallback;
}

export default function UploadPage() {
  const { dataset, setDataset } = useDataset();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quality, setQuality] = useState<any>(null);

  const [cfg, setCfg] = useState({
    num_records: 5000,
    fraud_rate: 0.05,
    num_clusters: 3,
    cluster_severity: "high",
    days: 30,
    inject_recent_burst: true,
    recent_burst_hours: 12,
  });

  async function runDemo() {
    setError(null);
    setBusy("generating");
    try {
      const ds = await generateDataset(cfg);
      setDataset(ds);
      try {
        const q = await getQuality(ds.id);
        setQuality(q.quality_report || q);
      } catch {
        // Quality preview is informational only - don't block the demo flow if it fails.
      }
      setBusy("analyzing");
      await analyzeDataset(ds.id, {});
      const refreshed = await getDataset(ds.id);
      setDataset(refreshed);
      setBusy(null);
      navigate("/");
    } catch (e: any) {
      console.error("Demo generation failed:", e);
      setError(extractErrorMessage(e, "Something went wrong generating the demo dataset. Check that the backend is running at " + API_BASE + "."));
      setBusy(null);
    }
  }

  async function handleFile(file: File) {
    setError(null);
    setBusy("uploading");
    try {
      const ds = await uploadDataset(file);
      setDataset(ds);
      try {
        const q = await getQuality(ds.id);
        setQuality(q.quality_report || q);
      } catch {
        // Quality preview is informational only - don't block the upload flow if it fails.
      }
      setBusy(null);
    } catch (e: any) {
      console.error("Upload failed:", e);
      setError(extractErrorMessage(e, "Upload failed. Check that the file is a valid CSV or JSON and the backend is running at " + API_BASE + "."));
      setBusy(null);
    }
  }

  async function runAnalysis() {
    if (!dataset) return;
    setBusy("analyzing");
    setError(null);
    try {
      await analyzeDataset(dataset.id, {});
      const refreshed = await getDataset(dataset.id);
      setDataset(refreshed);
      setBusy(null);
      navigate("/");
    } catch (e: any) {
      console.error("Analysis failed:", e);
      setError(extractErrorMessage(e, "Analysis failed. Check the backend logs."));
      setBusy(null);
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-8 py-10">
      <h1 className="text-xl font-semibold text-white">Upload &amp; Analyze</h1>
      <p className="mt-1 text-sm text-slate-500">
        Generate a synthetic demo dataset with realistic fraud scenarios, or upload your own transaction data (CSV / JSON).
      </p>

      {error && (
        <div className="mt-4 rounded-lg border border-risk-critical/40 bg-risk-critical/10 px-4 py-3 text-sm text-risk-critical">
          {error}
        </div>
      )}

      <div className="mt-6 grid grid-cols-2 gap-5">
        <Card>
          <CardHeader title="Demo Mode" subtitle="Generate synthetic data with injected fraud rings" />
          <div className="space-y-4 p-5">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Records">
                <input type="number" className="input" value={cfg.num_records}
                  onChange={(e) => setCfg({ ...cfg, num_records: Number(e.target.value) })} />
              </Field>
              <Field label="Fraud rate">
                <input type="number" step="0.01" className="input" value={cfg.fraud_rate}
                  onChange={(e) => setCfg({ ...cfg, fraud_rate: Number(e.target.value) })} />
              </Field>
              <Field label="Fraud clusters">
                <input type="number" className="input" value={cfg.num_clusters}
                  onChange={(e) => setCfg({ ...cfg, num_clusters: Number(e.target.value) })} />
              </Field>
              <Field label="Severity">
                <select className="input" value={cfg.cluster_severity}
                  onChange={(e) => setCfg({ ...cfg, cluster_severity: e.target.value })}>
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
              </Field>
              <Field label="Date range (days)">
                <input type="number" className="input" value={cfg.days}
                  onChange={(e) => setCfg({ ...cfg, days: Number(e.target.value) })} />
              </Field>
              <Field label="Recent burst window (hrs)">
                <input type="number" className="input" value={cfg.recent_burst_hours}
                  onChange={(e) => setCfg({ ...cfg, recent_burst_hours: Number(e.target.value) })} />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input type="checkbox" checked={cfg.inject_recent_burst}
                onChange={(e) => setCfg({ ...cfg, inject_recent_burst: e.target.checked })} />
              Concentrate fraud clusters in a recent burst window (recommended — makes spike detection visible)
            </label>
            <button
              onClick={runDemo}
              disabled={!!busy}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition hover:bg-accent-bright disabled:opacity-50"
            >
              {busy === "generating" || busy === "analyzing" ? (
                <><Loader2 size={16} className="animate-spin" /> {busy === "generating" ? "Generating…" : "Running analysis…"}</>
              ) : (
                <><Sparkles size={16} /> Generate & Analyze Demo Data</>
              )}
            </button>
          </div>
        </Card>

        <Card>
          <CardHeader title="Upload Your Data" subtitle="CSV or JSON transaction export" />
          <div className="p-5">
            <label className="flex cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-base-600 px-6 py-10 text-center transition hover:border-accent/50">
              <UploadCloud size={28} className="text-slate-500" />
              <div className="text-sm text-slate-300">Drop a file or click to browse</div>
              <div className="text-xs text-slate-500">.csv, .json, .jsonl — schema is inferred automatically</div>
              <input type="file" accept=".csv,.json,.jsonl" className="hidden"
                onChange={(e) => e.target.files?.[0] && handleFile(e.target.files[0])} />
            </label>

            {quality && (
              <div className="mt-4 space-y-2 rounded-lg border border-base-700 bg-base-800/50 p-4 text-xs">
                <div className="flex justify-between text-slate-400">
                  <span>Quality score</span>
                  <span className="font-mono text-slate-200">{quality.quality_score}%</span>
                </div>
                <div className="flex justify-between text-slate-400">
                  <span>Valid / total records</span>
                  <span className="font-mono text-slate-200">{quality.valid_records} / {quality.total_records}</span>
                </div>
                {quality.unique_counts && (
                  <div className="flex justify-between text-slate-400">
                    <span>Unique customers</span>
                    <span className="font-mono text-slate-200">{quality.unique_counts.unique_customers ?? "—"}</span>
                  </div>
                )}
                <button
                  onClick={runAnalysis}
                  disabled={!!busy}
                  className="mt-2 w-full rounded-lg bg-accent px-3 py-2 text-xs font-medium text-white hover:bg-accent-bright disabled:opacity-50"
                >
                  {busy === "analyzing" ? "Running analysis…" : "Run Full Analysis →"}
                </button>
              </div>
            )}
          </div>
        </Card>
      </div>

      <style>{`.input { background: #131a29; border: 1px solid #1c2536; border-radius: 8px; padding: 6px 10px; font-size: 13px; color: #e2e8f0; width: 100%; }
      .input:focus { outline: none; border-color: #5b8def; }`}</style>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <div className="mb-1 text-[11px] text-slate-500">{label}</div>
      {children}
    </label>
  );
}
