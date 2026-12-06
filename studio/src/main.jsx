import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import * as Sentry from "@sentry/react";
import App from "./App.jsx";
import { installClientGuard } from "./lib/clientGuard";
import "./styles.css";

try {
  const theme = localStorage.getItem("om.theme.v1") === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", theme);
} catch {
  document.documentElement.setAttribute("data-theme", "dark");
}

installClientGuard();

const sentryDsn =
  (import.meta.env.VITE_SENTRY_DSN || "").trim() ||
  "https://985af6a3fac74289a3ab5dbf7949c2eb@errors.dtok.io/16";
if (sentryDsn) {
  Sentry.init({
    dsn: sentryDsn,
    environment: import.meta.env.MODE || "production",
    release: import.meta.env.VITE_SENTRY_RELEASE || undefined,
    integrations: [Sentry.browserTracingIntegration()],
    tracesSampleRate: 1,
    // GlitchTip expects classic transaction envelopes (SDK 11 defaults to span streaming)
    traceLifecycle: "static",
    enableLogs: true,
    autoSessionTracking: false,
  });
  try {
    Sentry.logger.info("openmontage observability ready", { component: "studio" });
  } catch {
    /* logger optional */
  }
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <Sentry.ErrorBoundary fallback={<p style={{ padding: 24 }}>Something went wrong.</p>}>
      <App />
    </Sentry.ErrorBoundary>
  </StrictMode>,
);
