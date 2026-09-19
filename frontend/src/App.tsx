import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import HomePage from "./pages/HomePage";
import BagsPage from "./pages/BagsPage";
import ApparelPage from "./pages/ApparelPage";
import BarcodeScannerPage from "./pages/BarcodeScannerPage";

// Each feature is its own route/page (see pages/) rather than one long
// scrolling dashboard — the home page is just a set of doors into them.
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/bags" element={<BagsPage />} />
        <Route path="/apparel" element={<ApparelPage />} />
        <Route path="/scanner" element={<BarcodeScannerPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
