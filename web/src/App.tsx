import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ExplorePage } from "./pages/ExplorePage";
import { GraphPage } from "./pages/GraphPage";
import { HomePage } from "./pages/HomePage";
import { MapPage } from "./pages/MapPage";
import { MethodologyPage } from "./pages/MethodologyPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { BudgetLinesPage } from "./pages/BudgetLinesPage";
import { PaymentsPage } from "./pages/PaymentsPage";
import { SourceDetailPage } from "./pages/SourceDetailPage";
import { SourcesIndexPage } from "./pages/SourcesIndexPage";
import { StatusPage } from "./pages/StatusPage";
import { StoriesIndexPage } from "./pages/StoriesIndexPage";
import { StoryPage } from "./pages/StoryPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<HomePage />} />
          <Route path="explore" element={<ExplorePage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="graph" element={<GraphPage />} />
          <Route path="map" element={<MapPage />} />
          <Route path="stories" element={<StoriesIndexPage />} />
          <Route path="stories/:slug" element={<StoryPage />} />
          <Route path="payments" element={<PaymentsPage />} />
          <Route path="payments/:id" element={<PaymentsPage />} />
          <Route path="budget-lines" element={<BudgetLinesPage />} />
          <Route path="budget-lines/:id" element={<BudgetLinesPage />} />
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
