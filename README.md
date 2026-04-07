# Paper — Algorithmic Trading Platform

A production-grade, fully pluggable algorithmic trading platform targeting consistent daily returns. Everything configurable from the UI. Zero vendor lock-in.

## Financial Goals

| Metric | Value |
|---|---|
| Daily Target | 0.1% – 0.2% average |
| Monthly Return | ~2.2% – 4.4% |
| Annual Return | ~26% – 53% |
| Starting Capital | ₹10,000 |
| Monthly Top-up | 10% of principal |
| Ultimate Goal | ₹10,00,00,000 (10 Crore) |

## Tech Stack

### Backend
- **Runtime**: Python 3.12
- **Framework**: FastAPI (async)
- **Server**: Uvicorn + Gunicorn
- **ORM**: SQLAlchemy 2.0 (async)
- **Migrations**: Alembic
- **Task Queue**: APScheduler
- **Validation**: Pydantic v2
- **Security**: Cryptography (Fernet) for key encryption

### Frontend
- **Framework**: React 18 + TypeScript
- **Build**: Vite 5
- **UI**: Shadcn/UI + Tailwind CSS v4
- **Charts**: TradingView Lightweight Charts v4
- **State**: Zustand + TanStack Query v5
- **Forms**: React Hook Form + Zod

### Database
- **Primary**: PostgreSQL 16
- **Cache L1**: cachetools TTLCache (in-memory)
- **Cache L2**: DiskCache (file-based, persistent)
- **Cache L3**: Redis 7 (optional, enable when scaling)

### LLM Layer
- **Gateway**: LiteLLM (unified interface)
- **Providers**: Claude (Anthropic) | GPT | DeepSeek | Gemini | Mistral

## Getting Started

### Prerequisites
- Python 3.12+
- Node.js 20+
- PostgreSQL 16
- Docker (optional)

### Installation

```bash
# Clone the repo
git clone https://github.com/aaryanchaubey/paper.git
cd paper

# Copy environment config
cp .env.example .env
# Edit .env with your credentials

# Install Python dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Install frontend dependencies
cd frontend
npm install

# Start development server
cd ..
./run-dev.bat   # Windows
```

### Docker

```bash
docker-compose up --build
```

## Project Structure

```
paper/
├── backend/        # FastAPI application
├── frontend/       # React + TypeScript UI
├── alembic/        # Database migrations
├── docker/         # Docker configs
├── docs/           # Documentation
├── tests/          # Test suite
├── pocs/           # Proof of concepts
└── docker-compose.yml
```

## Scripts

| Script | Description |
|---|---|
| `run-dev.bat` | Start dev environment |
| `run-prod.bat` | Start production environment |
| `run-tests.bat` | Run test suite |
| `run-stop.bat` | Stop all services |

## License

Private repository. All rights reserved.
