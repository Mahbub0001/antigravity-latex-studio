# LaTeX Studio — Render Free Compile Worker (+ UptimeRobot)

Lightweight Dockerized **Tectonic XeTeX + Bengali font + SHA-256 LRU PDF cache** service for cloud compilation when the project owner's PC is offline.

## 3-Step Render Free Setup (Recommended)

1. Go to [dashboard.render.com](https://dashboard.render.com/) → **New +** → **Web Service** (or **Blueprint** to auto-read `render.yaml`).
2. Connect `Mahbub0001/antigravity-latex-studio` and configure (if not using Blueprint):
   - **Language:** `Docker`
   - **Root Directory:** `compile-worker`
   - **Instance Type:** `Free` (512 MB RAM)
   - **Region:** `Singapore` (closest to Supabase `ap-southeast-1`)
   - **Health Check Path:** `/health`
   - **Environment Variables:**
     - `WORKER_SECRET`: pick any random secret string (or copy auto-generated value from Blueprint)
3. Deploy, copy your Render public URL (e.g. `https://latex-studio-compile-worker.onrender.com`), then set two secrets in **Supabase Dashboard → Project `latex-studio-collab` → Edge Functions → Secrets**:
   - `KOYEB_COMPILE_URL` = `https://latex-studio-compile-worker.onrender.com`
   - `WORKER_SECRET` = *(same secret string)*

## Keep Awake with UptimeRobot (Free)

1. Go to [uptimerobot.com](https://uptimerobot.com/) → **Add New Monitor**
2. **Monitor Type:** `HTTP(s)`
3. **URL:** `https://latex-studio-compile-worker.onrender.com/health`
4. **Monitoring Interval:** `5 minutes`
5. Save — Render Free sleeps after 15 min idle, so a 5-min ping keeps it warm 24/7.
