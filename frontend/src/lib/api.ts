import axios from "axios";

export const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

export const api = axios.create({ baseURL: API_BASE });

// ---------------- Types ----------------
export interface Dataset {
  id: string;
  filename: string;
  file_type: string;
  uploaded_at: string;
  status: string;
  num_records: number;
  analysis_mode: string | null;
  unavailable_fields?: string[] | null;
  error_message?: string | null;
}

export interface Transaction {
  transaction_id: string;
  timestamp: string | null;
  customer_id: string;
  merchant_id: string;
  device_id: string;
  ip_address: string;
  amount: number;
  currency: string;
  country: string;
  city: string;
  payment_status: string;
  is_fraud: number | null;
  risk_score: number;
  risk_band: string;
  fraud_probability: number | null;
  anomaly_score: number | null;
  rule_score: number | null;
  recommended_action: string;
  cluster_id: string | null;
  triggered_rules: any[];
  top_reasons: any[];
}

export interface GenerateConfig {
  num_records: number;
  fraud_rate: number;
  num_clusters: number;
  cluster_severity: string;
  days: number;
  num_customers: number;
  num_merchants: number;
  seed?: number;
  inject_recent_burst: boolean;
  recent_burst_hours: number;
}

// ---------------- Dataset endpoints ----------------
export const generateDataset = (cfg: Partial<GenerateConfig>) =>
  api.post<Dataset>("/api/datasets/generate", cfg).then((r) => r.data);

export const uploadDataset = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return api.post<Dataset>("/api/datasets/upload", form).then((r) => r.data);
};

export const getDataset = (id: string) => api.get<Dataset>(`/api/datasets/${id}`).then((r) => r.data);

export const getQuality = (id: string) => api.get(`/api/datasets/${id}/quality`).then((r) => r.data);

export const getExposure = (id: string) => api.get(`/api/datasets/${id}/exposure`).then((r) => r.data);

export const getSummary = (id: string) => api.get(`/api/datasets/${id}/summary`).then((r) => r.data);

export const analyzeDataset = (id: string, body: any = {}) =>
  api.post(`/api/datasets/${id}/analyze`, body).then((r) => r.data);

// ---------------- Transactions ----------------
export const listTransactions = (params: Record<string, any>) =>
  api.get("/api/transactions", { params }).then((r) => r.data);

export const getTransaction = (txnId: string, datasetId: string) =>
  api.get(`/api/transactions/${txnId}`, { params: { dataset_id: datasetId } }).then((r) => r.data);

// ---------------- Spikes / Clusters ----------------
export const listSpikes = (datasetId: string) =>
  api.get("/api/spikes", { params: { dataset_id: datasetId } }).then((r) => r.data);

export const listClusters = (datasetId: string) =>
  api.get("/api/clusters", { params: { dataset_id: datasetId } }).then((r) => r.data);

export const getCluster = (clusterId: string, datasetId: string) =>
  api.get(`/api/clusters/${clusterId}`, { params: { dataset_id: datasetId } }).then((r) => r.data);

// ---------------- Review ----------------
export const listReviewCases = (datasetId: string, status?: string) =>
  api.get("/api/review/cases", { params: { dataset_id: datasetId, status } }).then((r) => r.data);

export const approveCase = (caseId: string, body: any) =>
  api.post(`/api/review/cases/${caseId}/approve`, body).then((r) => r.data);

export const rejectCase = (caseId: string, body: any) =>
  api.post(`/api/review/cases/${caseId}/reject`, body).then((r) => r.data);

export const overrideCase = (caseId: string, body: any) =>
  api.post(`/api/review/cases/${caseId}/override`, body).then((r) => r.data);

// ---------------- Model / Audit ----------------
export const getModelMetrics = (datasetId: string) =>
  api.get("/api/model/metrics", { params: { dataset_id: datasetId } }).then((r) => r.data);

export const getModelThresholds = (datasetId: string) =>
  api.get("/api/model/thresholds", { params: { dataset_id: datasetId } }).then((r) => r.data);

export const getAudit = (params: Record<string, any>) =>
  api.get("/api/audit", { params }).then((r) => r.data);

// ---------------- Investigator ----------------
export const queryInvestigator = (datasetId: string, question: string) =>
  api.post("/api/investigator/query", { question }, { params: { dataset_id: datasetId } }).then((r) => r.data);
