## Weather Station Server (FastAPI + Postgres + Docker)

### 1) Setup
Copy env:
- cp .env.example .env
- edit .env (set POSTGRES_PASSWORD, API_KEY)

### 2) Run
- docker compose up -d --build

### 3) Check
- curl http://localhost:9100/health
- Open dashboard: http://<VM_IP>:9100/

### 4) Ingest
POST /api/measurements with header X-API-Key
