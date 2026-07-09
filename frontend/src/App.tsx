import { Route, Routes } from "react-router-dom";

import Header from "./components/Header";
import AdminView from "./views/AdminView";
import AnalyticsView from "./views/AnalyticsView";
import CurveExplorerView from "./views/CurveExplorerView";
import PricingView from "./views/PricingView";
import SurfacesView from "./views/SurfacesView";
import "./App.css";

export default function App() {
  return (
    <div className="app">
      <Header />
      <main className="app-main">
        <Routes>
          <Route path="/" element={<PricingView />} />
          <Route path="/explorer" element={<CurveExplorerView />} />
          <Route path="/analytics" element={<AnalyticsView />} />
          <Route path="/surfaces" element={<SurfacesView />} />
          {/* Not linked from the trader nav (ui/specification.md). */}
          <Route path="/admin" element={<AdminView />} />
        </Routes>
      </main>
    </div>
  );
}
