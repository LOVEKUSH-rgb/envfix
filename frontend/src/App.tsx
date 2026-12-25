import { useEffect, useState } from "react";
import { hashForRoute, routeFromHash, workspaceRoutes, type WorkspaceRouteId } from "./app/routes";

export default function App() {
  const [activeRoute, setActiveRoute] = useState<WorkspaceRouteId>(() => routeFromHash(window.location.hash));
  const currentRoute = workspaceRoutes.find((route) => route.id === activeRoute) ?? workspaceRoutes[0];

  useEffect(() => {
    const syncRoute = () => setActiveRoute(routeFromHash(window.location.hash));
    window.addEventListener("hashchange", syncRoute);
    return () => window.removeEventListener("hashchange", syncRoute);
  }, []);

  return (
    <div className="workspace">
      <aside className="sidebar">
        <a className="brand" href={hashForRoute("overview")} aria-label="EnvFix overview">
          <span className="brand-mark">E</span>
          <span>envfix</span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="navigation" aria-label="Workspace navigation">
          {workspaceRoutes.map((route) => (
            <a
              key={route.id}
              href={hashForRoute(route.id)}
              className={activeRoute === route.id ? "nav-link active" : "nav-link"}
              aria-current={activeRoute === route.id ? "page" : undefined}
            >
              <span className="nav-indicator" />
              {route.label}
            </a>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className="status-dot" />
          Migration preview
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">Workspace <span>/</span> {currentRoute.label}</div>
          <div className="preview-label">PREVIEW · NOT CONNECTED TO YOUR WORKSPACE</div>
        </header>
        <section className="page" aria-live="polite">
          <div className="eyebrow">ENVFIX WORKSPACE</div>
          <h1>{currentRoute.id === "overview" ? "Everything you need to get work done." : currentRoute.label}</h1>
          <p className="lead">{currentRoute.description}</p>
          <div className="notice">
            <span className="notice-mark">i</span>
            <p>This is the new React + TypeScript frontend foundation. Your existing EnvFix application remains unchanged while its features are migrated and tested one area at a time.</p>
          </div>
          {activeRoute === "overview" ? (
            <div className="section">
              <div className="section-heading">
                <div>
                  <h2>Explore the workspace</h2>
                  <p>Each area will be connected to the existing EnvFix APIs during its migration.</p>
                </div>
                <span className="count">{workspaceRoutes.length} AREAS</span>
              </div>
              <div className="feature-grid">
                {workspaceRoutes.filter((route) => route.id !== "overview").map((route) => (
                  <a className="feature-card" href={hashForRoute(route.id)} key={route.id}>
                    <span className="card-arrow">↗</span>
                    <h3>{route.label}</h3>
                    <p>{route.purpose}</p>
                  </a>
                ))}
              </div>
            </div>
          ) : (
            <div className="feature-placeholder">
              <div className="placeholder-icon">✳</div>
              <h2>{currentRoute.label} is mapped and ready for migration</h2>
              <p>{currentRoute.purpose}</p>
              <p className="muted">The current production page is still available in the existing EnvFix app.</p>
              <a className="back-link" href={hashForRoute("overview")}>← Back to overview</a>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
