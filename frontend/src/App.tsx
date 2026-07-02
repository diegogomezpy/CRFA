import YieldSurface3D from "./components/YieldSurface3D";
import "./App.css";

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <h1>CRFA · Yield Curve Surface</h1>
        <p className="subtitle">
          PYG sovereign zero curve across time. The colored{" "}
          <strong>surface</strong> is linearly interpolated between periods; the
          dark <strong>ribs</strong> mark actual monthly observation dates. Gaps
          are tenors/dates with no published data (BCP coverage grew from ~1.5y
          in 2017 to 10y today). Drag to rotate · scroll to zoom.
        </p>
      </header>
      <main className="surface-container">
        <YieldSurface3D />
      </main>
    </div>
  );
}
