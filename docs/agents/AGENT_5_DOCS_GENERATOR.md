# AGENT 5 — DOCUMENTATION GENERATOR
## Implementation Guide

**Assigned To**: Claude Instance 5
**Owns**: All docs/ content, README files per module
**Tools**: FastAPI auto-docs, manual analysis, code reading

---

## Mission
Ensure every module has complete living documentation.
Maintain accuracy as other agents build. No doc should be stale.

---

## Documentation Ownership Map

```
docs/
├── HLD.md                 ← DONE (whole system)
├── MLD.md                 ← DONE (whole system)
├── LLD.md                 ← DONE (whole system)
├── functional/
│   └── FUNCTIONAL_SPEC.md ← DONE
├── api/
│   └── API_DOCS.md        ← DONE
└── agents/
    ├── AGENT_1_LLM_SPECIALIST.md      ← DONE
    ├── AGENT_2_BACKEND_ENGINEER.md    ← DONE
    ├── AGENT_3_BACKEND_ENGINEER_2.md  ← DONE
    ├── AGENT_4_ARCHITECT_DEVOPS.md    ← DONE
    ├── AGENT_5_DOCS_GENERATOR.md      ← THIS FILE
    ├── AGENT_6_MENTOR_TEACHER.md      ← DONE
    └── ANTIGRAVITY_FRONTEND_PLAN.md   ← DONE

TO CREATE (as other agents build):
docs/modules/
├── llm/HLD.md, MLD.md, LLD.md, FUNCTIONAL.md
├── brokers/HLD.md, MLD.md, LLD.md, FUNCTIONAL.md
├── strategies/HLD.md, MLD.md, LLD.md, FUNCTIONAL.md, BACKTESTING_GUIDE.md
├── risk/HLD.md, LLD.md, FUNCTIONAL.md
├── data/HLD.md, LLD.md
├── goals/HLD.md, FUNCTIONAL.md
└── frontend/HLD.md, COMPONENT_GUIDE.md, SETTINGS_USER_GUIDE.md

docs/adr/
├── ADR-001-fastapi-over-django.md
├── ADR-002-litellm-gateway.md
├── ADR-003-postgresql-primary.md
├── ADR-004-parallel-paper-live.md
└── ADR-005-dhan-first-live-broker.md

docs/guides/
├── GETTING_STARTED.md
├── ADDING_NEW_STRATEGY.md
├── ADDING_NEW_BROKER.md
├── BACKTESTING_GUIDE.md
└── SETTINGS_USER_GUIDE.md
```

---

## Architecture Decision Records (ADRs)

### ADR-001: FastAPI over Django/Flask
```
Status: Accepted
Decision: FastAPI with Uvicorn
Rationale: Native async, auto OpenAPI, Pydantic v2, WebSocket native
Consequences: No built-in admin (custom UI replaces), less ORM magic (fine with SQLAlchemy)
```

### ADR-002: LiteLLM as Gateway
```
Status: Accepted
Decision: LiteLLM wraps all LLM providers
Rationale: One interface for Claude/GPT/DeepSeek/Gemini/Mistral. User's LiteLLM key works directly.
Consequences: LiteLLM dependency (~actively maintained), minor overhead
```

### ADR-003: Paper + Live Run in Parallel
```
Status: Accepted
Decision: Both modes run simultaneously, own dashboards, own P&L
Rationale: Real-world validation vs paper comparison. Catch execution divergence.
Consequences: Double compute for scans/monitors. Strict mode separation in all DB records.
```

### ADR-004: Dhan First Live Broker
```
Status: Accepted
Decision: Dhan as first live broker (free API, ₹20/trade)
Migration: Zerodha Kite Connect at ₹50,000+ capital
Rationale: Free API means no monthly cost eating into ₹10,000 capital.
Consequences: Dhan credentials needed. Code written pluggably, Zerodha is config change only.
```

### ADR-005: PostgreSQL Primary DB
```
Status: Accepted
Decision: PostgreSQL 16 via SQLAlchemy 2.0 async
Rationale: JSONB for strategy params/LLM logs, advanced indexing, DBeaver native, free.
Alternatives considered: MongoDB (no SQL for reports), SQLite (not production-ready at scale)
Migration path: SQLite for local testing (factory supports it via DB_TYPE env)
```

---

## Documentation Maintenance Rules

```
Rule 1: Every new API endpoint → update docs/api/API_DOCS.md same day
Rule 2: Every schema change → update docs/LLD.md same day
Rule 3: Every architectural decision → new ADR within 24 hours
Rule 4: Every new strategy → update strategies/LLD.md + ADDING_NEW_STRATEGY.md
Rule 5: GETTING_STARTED.md must work from scratch (test monthly)
Rule 6: Module READMEs explain setup + usage for that module only
```

---

## Getting Started Guide Template

### docs/guides/GETTING_STARTED.md

```markdown
# Getting Started

## Prerequisites
- Python 3.12+
- Node.js 20+
- Docker + Docker Compose
- DBeaver (for DB management)
- Git

## Step 1: Clone and Setup
\`\`\`bash
git clone <repo>
cd algo-trading
cp .env.example .env
\`\`\`

## Step 2: Generate Encryption Key
\`\`\`bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Copy output → ENCRYPTION_KEY in .env
\`\`\`

## Step 3: Start Infrastructure
\`\`\`bash
docker-compose up -d postgres redis
\`\`\`

## Step 4: Setup Backend
\`\`\`bash
cd backend
pip install -r requirements.txt
alembic upgrade head      # creates all tables
python db/seed.py         # seeds default data
uvicorn main:app --reload
\`\`\`

## Step 5: Setup Frontend (Antigravity agent built this)
\`\`\`bash
cd frontend
npm install
npm run dev
\`\`\`

## Step 6: Verify
Open http://localhost:5173
- Dashboard shows Paper mode active
- Settings → Broker → Internal Simulation selected
- Settings → LLM → Enter your LiteLLM API key → Test Connection

## Step 7: First Paper Trade
- Settings → Strategies → Enable ORB for Paper
- Dashboard should show paper trading active
- Signals appear in Strategies page after 9:30 AM IST
```

---

## Testing Checklist (Docs Agent)
- [ ] All ADRs written
- [ ] GETTING_STARTED.md tested from scratch on fresh machine
- [ ] Module docs exist for all 6 backend modules
- [ ] Frontend component guide complete
- [ ] Settings user guide covers every setting
- [ ] Backtesting guide reviewed for accuracy
- [ ] API docs match actual FastAPI endpoints
- [ ] OpenAPI at /docs shows all endpoints with descriptions
