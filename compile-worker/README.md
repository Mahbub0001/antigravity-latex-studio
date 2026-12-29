# LaTeX Studio — Koyeb Free Compile Worker

Lightweight Dockerized **Tectonic XeTeX + Bengali font + SHA-256 LRU PDF cache** service for always-on cloud compilation when the project owner's PC is offline.

## 3-Step Koyeb Free Setup

1. Go to [app.koyeb.com](https://app.koyeb.com/) → **Create Service** → **GitHub** → select `Mahbub0001/antigravity-latex-studio`.
2. Configure:
   - **Builder:** `Dockerfile`
   - **Work directory:** `compile-worker`
   - **Instance:** `Free` (0.1 vCPU, 512 MB RAM, no sleep)
   - **Port:** `8000`
   - **Health check:** `GET /health`
   - **Environment variables:**
     - `WORKER_SECRET`: pick any random secret string
3. Deploy, copy your Koyeb public URL (e.g. `https://your-app.koyeb.app`), then set two secrets in **Supabase Dashboard → Project `latex-studio-collab` → Edge Functions → Secrets**:
   - `KOYEB_COMPILE_URL` = `https://your-app.koyeb.app`
   - `WORKER_SECRET` = *(same secret string)*

> Optional: Add `https://your-app.koyeb.app/health` in UptimeRobot to get downtime alerts.
