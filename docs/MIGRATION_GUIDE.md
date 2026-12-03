# Migration Guide: Publishing to `vikassangwal/jarvis-omega-infinity`

This guide explains how to push the hardened **JARVIS OMEGA ∞** repository to the destination GitHub repository `https://github.com/vikassangwal/jarvis-omega-infinity` and deploy securely.

---

## 1. Resolving `403` Write Permission on Destination Repository

During initial automated setup, writing directly to `vikassangwal/jarvis-omega-infinity` may return `HTTP 403` if your local credential helper lacks write scope or collaborator access to the target repo.

### Option A — Personal Access Token (HTTPS)
1. Create a fine-grained GitHub PAT with **Contents: Read and Write** (and **Workflows: Read and Write** if pushing `.github/workflows/*.yml`) scoped to `vikassangwal/jarvis-omega-infinity`.
2. Configure the remote and push cleanly:
```bash
git remote add infinity https://github.com/vikassangwal/jarvis-omega-infinity.git
git push -u infinity main
```
3. When prompted by Git Credential Manager, authenticate using the token with write access to `jarvis-omega-infinity`.

### Option B — SSH Key
```bash
git remote set-url infinity git@github.com:vikassangwal/jarvis-omega-infinity.git
ssh -T git@github.com
git push -u infinity main
```

---

## 2. Environment & Secret Migration Checklist

Before starting **JARVIS OMEGA ∞** in production, configure:
```bash
export ENVIRONMENT=production
export REQUIRE_AUTH=true
export JARVIS_API_KEY="<strong-random-api-key>"
export JWT_SECRET="<64-char-random-secret>"
export CLOUD_API_ALLOWED=false   # Set true only if outbound cloud inference is desired
```

Note that `REQUIRE_AUTH` now defaults to `true`. Clients must obtain a bearer token from `POST /api/v1/auth/token` using the configured `JARVIS_API_KEY` or connect WebSockets with `Authorization: Bearer <token>`.

---

## 3. Database Migration Setup (Alembic)

Initialize or upgrade local SQLite (or configured `DATABASE_URL`) schema:
```bash
cd backend
python -m alembic -c alembic.ini upgrade head
```

---

## 4. Docker Deployment Profiles

- **8 GB RAM CPU-Only Local Profile**:
  ```bash
  docker compose -f docker-compose.lightweight.yml up -d --build
  ```
- **Full Hardened Production Profile** (internal `jarvis-internal` network isolates Redis/Neo4j/ChromaDB/Ollama/monitoring):
  ```bash
  docker compose -f docker-compose.prod.yml up -d --build
  ```

---

## 5. Pre-Push Verification Commands

```bash
# Backend
backend/.venv/Scripts/python.exe -m pytest backend/tests/ -v
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head

# Frontend
cd frontend
npm run lint
npx tsc --noEmit
npm test
npm run build
```
