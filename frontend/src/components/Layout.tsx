import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useDataset } from "../lib/DatasetContext";
import {
  LayoutDashboard, Upload, ListTree, TrendingUp, Network,
  ClipboardCheck, MessageSquareText, Gauge, FileClock, ShieldAlert,
} from "lucide-react";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/upload", label: "Upload / Generate", icon: Upload },
  { to: "/transactions", label: "Transactions", icon: ListTree },
  { to: "/spikes", label: "Fraud Spikes", icon: TrendingUp },
  { to: "/clusters", label: "Clusters", icon: Network },
  { to: "/review", label: "Review Queue", icon: ClipboardCheck },
  { to: "/investigator", label: "AI Investigator", icon: MessageSquareText },
  { to: "/model", label: "Model Evaluation", icon: Gauge },
  { to: "/audit", label: "Audit Trail", icon: FileClock },
];

export default function Layout() {
  const { dataset } = useDataset();
  const navigate = useNavigate();

  return (
    <div className="flex min-h-screen bg-base-950 text-slate-200">
      <aside className="flex w-64 flex-shrink-0 flex-col border-r border-base-700 bg-base-900">
        <div className="flex items-center gap-2.5 border-b border-base-700 px-5 py-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent/15">
            <ShieldAlert size={18} className="text-accent-bright" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">AI Risk Sentinel</div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500">Risk Intelligence</div>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 px-3 py-4">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${
                  isActive
                    ? "bg-accent/15 text-accent-bright font-medium"
                    : "text-slate-400 hover:bg-base-800 hover:text-slate-200"
                }`
              }
            >
              <Icon size={16} />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-base-700 p-4">
          {dataset ? (
            <button
              onClick={() => navigate("/upload")}
              className="w-full rounded-lg border border-base-700 bg-base-850 px-3 py-2.5 text-left transition hover:border-accent/40"
            >
              <div className="truncate text-xs font-medium text-slate-200">{dataset.filename}</div>
              <div className="mt-1 flex items-center gap-1.5 text-[10px] text-slate-500">
                <span className={`h-1.5 w-1.5 rounded-full ${
                  dataset.status === "analyzed" ? "bg-risk-low" : dataset.status === "failed" ? "bg-risk-critical" : "bg-risk-medium"
                }`} />
                {dataset.status} · {dataset.num_records.toLocaleString()} rows
              </div>
            </button>
          ) : (
            <button
              onClick={() => navigate("/upload")}
              className="w-full rounded-lg border border-dashed border-base-600 px-3 py-2.5 text-xs text-slate-500 hover:border-accent/40 hover:text-slate-300"
            >
              No dataset loaded — click to start
            </button>
          )}
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
}
