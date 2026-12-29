import { createRoot } from "react-dom/client";
import "./app.css";
import { Toast } from "./components/ui.jsx";
import { Home } from "./pages/Home.jsx";
import { Tender } from "./pages/Tender.jsx";
import { Company, Rates, Tenders } from "./pages/Tenders.jsx";
import { inClaude } from "./platform/index.js";
import { boot, useS } from "./state.js";

function App() {
  const S = useS(), at = S.view === "tender" ? "tenders" : S.view, V = { tenders: Tenders, rates: Rates, company: Company, tender: Tender }[S.view];
  return <><header className="top"><a className="brand" href="#home" aria-label="Esti home"><svg viewBox="0 0 28 28" aria-hidden="true"><path d="M3 3v22h22M3 14h13M3 3h22" fill="none" stroke="currentColor" strokeWidth="5" /></svg>Esti</a><nav aria-label="Main">{[["tenders", "Tenders"], ["rates", "My rates"], ["company", "Settings"]].map(([k, n]) => <a key={k} href={"#" + k} aria-current={at === k ? "page" : undefined}>{n}</a>)}</nav>{inClaude && <span className="host"><claude-people /><claude-share /></span>}</header>{S.view === "home" ? <Home /> : <main id="app">{S.ready ? <V /> : <p>Opening your tenders…</p>}</main>}<Toast /></>;
}
createRoot(document.getElementById("root")).render(<App />); boot();
