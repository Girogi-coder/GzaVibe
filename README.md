# 🧭 LocalScout — AI Travel Intelligence Platform

## Setup Instructions

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set your Gemini API keys
Open the `.env` file and replace the placeholder values:
```
GEMINI_KEY_1=your_actual_key_here
GEMINI_KEY_2=your_actual_key_here
...
```

Then load the `.env` file before running:
```bash
# Linux/Mac
export $(cat .env | xargs)

# Windows PowerShell
Get-Content .env | ForEach-Object { $parts = $_ -split '=', 2; [System.Environment]::SetEnvironmentVariable($parts[0], $parts[1]) }
```

### 3. Run the app
```bash
python app.py
```

Open your browser at: **http://localhost:5000**

---

## Pages
| Route | Description |
|-------|-------------|
| `/login` | Login page |
| `/register` | Register page |
| `/home` | Home page with features + pricing |
| `/explore` | Explore any city |
| `/safety` | Safety analysis |
| `/budget` | Budget optimizer |
| `/gems` | Hidden gems finder |
| `/chat` | AI chat with history |
| `/profile` | User profile + full chat log |

## API Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/chat` | POST | General AI travel chat |
| `/api/safety` | POST | Safety analysis |
| `/api/budget` | POST | Budget plan generation |
| `/api/gems` | POST | Hidden gems finder |
| `/api/explore` | POST | City overview |

## Gemini Failover System
The app cycles through up to 10 API keys automatically. If one key hits a rate limit or error, it instantly tries the next one — ensuring 24/7 uptime.

## Database
SQLite is used for MVP. The database file (`localscout.db`) is auto-created in the `instance/` folder on first run. It stores:
- User accounts (hashed passwords)
- Full chat history per user per page
