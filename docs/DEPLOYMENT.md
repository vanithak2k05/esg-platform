# Deployment (Docker)

The Dockerfile builds the React app, installs Tesseract + Python deps, and serves API + dashboard on `$PORT` (default 8000).
**Not yet built in the authoring environment (no Docker daemon): run step 1 locally first.**

1. `docker build -t esg-platform . && docker run -p 8000:8000 -v esg-data:/data esg-platform` then open http://localhost:8000/api/health
2. **Render** (simplest): push to GitHub -> Render dashboard -> New -> Blueprint -> select the repo (uses `render.yaml`). Set `ESG_API_KEY` (recommended for a public URL). Free instances sleep and lose data on redeploy; use the paid plan + disk for persistence.
3. **Google Cloud Run**: `gcloud run deploy esg --source . --allow-unauthenticated --memory 1Gi --set-env-vars ESG_API_KEY=...` (data in `/data` is ephemeral; fine for a demo).
4. After deploy: open the URL, upload `sample_data/Veridian*`, run the workflow, and confirm Accuracy page shows the scores. Check `/api/health` returns 12 agents.

Public URLs must be reachable without login for the submission form.
