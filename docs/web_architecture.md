# Web architecture (Phase 0)

The web interface is a local React + TypeScript application; a small FastAPI process serves `/api/*` and the built single-page app on `127.0.0.1`. Vite proxies API requests to that local process during development. The launcher owns both processes in development and serves the built UI in normal mode. No browser code reads project files, environment files, or model credentials.

The Python research pipeline remains authoritative. `src/dashboard/data.py` is the shared read and aggregation layer for the later results API, so web pages must not duplicate its metric calculations. Simulation and analysis outputs can be large or absent; API work will read published aggregates and metadata only, with explicit missing-data states. Existing Streamlit and orchestration code remain independent of the web app.

The interface starts in French, with English catalogs, shared design tokens, an always-visible conditional-results notice, and a global status bar. Phase 0 supplies the shell and health endpoint. Results, replay, live-session controls, approvals, and documentation views are introduced in their later phases.
