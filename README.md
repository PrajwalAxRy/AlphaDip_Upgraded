# AlphaDip v3

AlphaDip is a two-part dashboard that monitors selected US stocks and shows how far each stock is down from its adjusted-close highs across four windows:

- 6 month high
- 1 year high
- 3 year high
- 5 year high

Clicking any stock in the table opens a detail page with a 1-year daily trend graph.

## Architecture

- Backend: FastAPI + yfinance (Python)
- Frontend: React + Vite + Recharts
- Data source: yfinance historical data and market price when available

## Project Structure

- `backend/app/main.py` FastAPI routes
- `backend/app/services/market_data.py` yfinance fetch + drawdown calculations
- `backend/app/config/watchlist.py` fixed watchlist configuration
- `frontend/src/pages/DashboardPage.jsx` main table page
- `frontend/src/pages/StockDetailPage.jsx` click-through trend page

## Backend Setup

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Backend URLs:

- Health: `http://localhost:8000/health`
- Dashboard API: `http://localhost:8000/api/dashboard`
- Trend API: `http://localhost:8000/api/stocks/AAPL/trend?range=1y`

## Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend URL:

- `http://localhost:5173`

By default, Vite proxies `/api` requests to `http://localhost:8000`.

## One-Click Run In VS Code

After installing dependencies once, you can launch backend and frontend together:

```bash
cd backend
pip install -r requirements.txt

cd ../frontend
npm install
```

Then in VS Code:

1. Open Command Palette (`Ctrl+Shift+P`) and run `Tasks: Run Task`.
2. Select `dev:all`.A
3. Use `Tasks: Terminate Task` to stop running servers.

Important: `Tasks: Run Task` is a VS Code Command Palette action, not a PowerShell command.

The task configuration is in `.vscode/tasks.json`.

## Optional Frontend Env

Create `frontend/.env` if you want to bypass Vite proxy:

```bash
VITE_API_BASE_URL=http://localhost:8000
```

## Notes

- Current price uses yfinance market price when available, then falls back to latest close.
- High windows are computed from adjusted close data.
- Drawdown values are clamped at 0% if current price is above a window high.
