import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { BudgetLineRecordPage } from "./pages/BudgetLineRecordPage";
import { BudgetLinesPage } from "./pages/BudgetLinesPage";
import { ExplorePage } from "./pages/ExplorePage";
import { FlagRecordPage } from "./pages/FlagRecordPage";
import { GraphPage } from "./pages/GraphPage";
import { HomePage } from "./pages/HomePage";
import { MapPage } from "./pages/MapPage";
import { MethodologyPage } from "./pages/MethodologyPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PartyRecordPage } from "./pages/PartyRecordPage";
import { PaymentRecordPage } from "./pages/PaymentRecordPage";
import { PaymentsPage } from "./pages/PaymentsPage";
import { SourceDetailPage } from "./pages/SourceDetailPage";
import { SourcesIndexPage } from "./pages/SourcesIndexPage";
import { StatusPage } from "./pages/StatusPage";
import { StoriesIndexPage } from "./pages/StoriesIndexPage";
import { StoryPage } from "./pages/StoryPage";
import { TenderRecordPage } from "./pages/TenderRecordPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<HomePage />} />
          <Route path="explore" element={<ExplorePage />} />
          <Route path="explore/tenders/:id" element={<TenderRecordPage />} />
          <Route path="explore/parties/:id" element={<PartyRecordPage />} />
          <Route path="explore/flags/:id" element={<FlagRecordPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="graph" element={<GraphPage />} />
          <Route path="map" element={<MapPage />} />
          <Route path="stories" element={<StoriesIndexPage />} />
          <Route path="stories/:slug" element={<StoryPage />} />
          <Route path="payments" element={<PaymentsPage />} />
          <Route path="payments/:id" element={<PaymentRecordPage />} />
          <Route path="budget-lines" element={<BudgetLinesPage />} />
          <Route path="budget-lines/:id" element={<BudgetLineRecordPage />} />
          <Route path="sources" element={<SourcesIndexPage />} />
          <Route path="sources/:id" element={<SourceDetailPage />} />
          <Route path="methodology" element={<MethodologyPage />} />
          <Route path="status" element={<StatusPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
