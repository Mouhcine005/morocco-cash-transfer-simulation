# Web assumptions

- The web service is for local use and binds only to `127.0.0.1`; Vite development requests use a same-origin `/api` proxy.
- Phase 0 health reports model names from the existing orchestration environment mapping and only whether a Gemini key is present. It never returns the key or `.env` contents. Key presence is checked server-side; the browser receives only a boolean.
- Health data availability means that expected result, configuration, registry, and orchestration paths exist. It does not parse or load the large simulation output.
- The existing Streamlit dashboard and `src/dashboard/data.py` remain the reference for all later result values and formatting.
- API-served live approvals are a local request/response file handshake under the run's orchestration output directory. The browser receives only a short-lived approval request and decision; the existing Person 1 confirmation token remains inside the Python process.
- The API process keeps the subprocess handle and approval responses in memory. Completed JSONL event journals and older markdown session logs survive restarts; reattachment to a still-running subprocess after an API restart is not currently implemented.
- A scripted demo depends on the repository's MCP servers and an eligible reportable run. The web app therefore reports a missing run or unavailable server as a real error instead of substituting generated values.
- The bundled demo report, memory sample, and scripted-session transcript are verbatim copies of recorded `run_0005` outputs. When local orchestration outputs are absent, the API serves these read-only fixtures. The older Markdown transcript predates structured event journals, so the API normalizes its recorded decisions and tool outcomes into an ordered, partial replay; original per-event timestamps and durations are omitted because the source did not record them.
- The interface uses native React/CSS for the compact pipeline and table layouts; charting uses Recharts. No remote fonts, icons, telemetry, or browser-side model calls are used.
- Local build dependencies may be installed for development, but no dependency is fetched or contacted by the running application.
