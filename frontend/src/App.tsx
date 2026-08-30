import { BrowserRouter, Routes, Route } from "react-router-dom";
import { DatasetProvider } from "./lib/DatasetContext";
import ErrorBoundary from "./components/ErrorBoundary";
import Layout from "./components/Layout";
import DashboardPage from "./pages/DashboardPage";
import UploadPage from "./pages/UploadPage";
import TransactionsPage from "./pages/TransactionsPage";
import TransactionDetailPage from "./pages/TransactionDetailPage";
import SpikesPage from "./pages/SpikesPage";
import ClustersPage from "./pages/ClustersPage";
import ClusterDetailPage from "./pages/ClusterDetailPage";
import ReviewPage from "./pages/ReviewPage";
import InvestigatorPage from "./pages/InvestigatorPage";
import ModelPage from "./pages/ModelPage";
import AuditPage from "./pages/AuditPage";

export default function App() {
  return (
    <ErrorBoundary>
      <DatasetProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/upload" element={<UploadPage />} />
              <Route path="/transactions" element={<TransactionsPage />} />
              <Route path="/transactions/:transactionId" element={<TransactionDetailPage />} />
              <Route path="/spikes" element={<SpikesPage />} />
              <Route path="/clusters" element={<ClustersPage />} />
              <Route path="/clusters/:clusterId" element={<ClusterDetailPage />} />
              <Route path="/review" element={<ReviewPage />} />
              <Route path="/investigator" element={<InvestigatorPage />} />
              <Route path="/model" element={<ModelPage />} />
              <Route path="/audit" element={<AuditPage />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </DatasetProvider>
    </ErrorBoundary>
  );
}
