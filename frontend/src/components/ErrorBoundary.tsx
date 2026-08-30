import { Component, type ReactNode } from "react";

interface Props { children: ReactNode }
interface State { error: Error | null }

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: any) {
    console.error("Unhandled UI error:", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-base-950 px-8">
          <div className="max-w-lg rounded-xl border border-risk-critical/40 bg-risk-critical/10 p-6">
            <h1 className="text-sm font-semibold text-risk-critical">Something went wrong rendering this page</h1>
            <p className="mt-2 text-xs text-slate-400">
              {this.state.error.message || "An unexpected error occurred."}
            </p>
            <p className="mt-3 text-xs text-slate-500">
              Open your browser console for the full stack trace. Try reloading, or click below to reset the loaded dataset.
            </p>
            <div className="mt-4 flex gap-2">
              <button
                onClick={() => window.location.reload()}
                className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-white"
              >
                Reload
              </button>
              <button
                onClick={() => { sessionStorage.clear(); window.location.href = "/"; }}
                className="rounded-lg border border-base-700 px-3 py-1.5 text-xs text-slate-300"
              >
                Clear data & go home
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
