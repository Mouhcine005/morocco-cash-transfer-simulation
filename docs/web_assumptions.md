# Web assumptions

- The web service is for local use and binds only to `127.0.0.1`; Vite development requests use a same-origin `/api` proxy.
- Phase 0 health reports model names from the existing orchestration environment mapping and only whether a Gemini key is present. It never returns the key or `.env` contents. Key presence is checked server-side; the browser receives only a boolean.
- Health data availability means that expected result, configuration, registry, and orchestration paths exist. It does not parse or load the large simulation output.
- The existing Streamlit dashboard and `src/dashboard/data.py` remain the reference for all later result values and formatting.
- Phase boundaries in the supplied prompt are release boundaries: Phase 0 will not imply that later read-only results, pipeline replay, live runs, or approval flows are implemented.
- Local build dependencies may be installed for development, but no dependency is fetched or contacted by the running application.
