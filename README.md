# LeagueX Backend

FastAPI + SQLite backend for LeagueX Telegram Mini App.

## Files
```
leaguex-backend/
├── main.py          # All API routes
├── database.py      # SQLite models
├── requirements.txt # Dependencies
├── Procfile         # Railway start command
├── railway.toml     # Railway config
├── admin.html       # Admin dashboard (open in browser)
└── README.md
```

## API Endpoints

### User
| Method | Route | Description |
|--------|-------|-------------|
| GET | /user/me | Get my profile |
| POST | /user/tap | Record taps |
| POST | /user/sync | Full state sync |
| POST | /user/daily | Claim daily reward |
| POST | /user/referral/{id} | Apply referral |
| GET | /user/referrals | My referrals |
| GET | /user/rank | My leaderboard rank |
| POST | /user/wallet | Connect wallet |
| DELETE | /user/wallet | Disconnect wallet |

### Public
| Method | Route | Description |
|--------|-------|-------------|
| GET | /leaderboard | Top 50 players |

### Admin (requires x-admin-key header)
| Method | Route | Description |
|--------|-------|-------------|
| GET | /admin/stats | Platform overview |
| GET | /admin/users | All users |
| POST | /admin/grant | Grant coins |
| POST | /admin/ban | Ban/unban user |
| GET | /admin/transactions | Transaction log |

---

## Deploy to Railway (Free)

### Step 1 — Push to GitHub
Create a new GitHub repo called `leaguex-backend` and push all these files.

### Step 2 — Deploy on Railway
1. Go to https://railway.app and sign up
2. Click **New Project → Deploy from GitHub**
3. Select your `leaguex-backend` repo
4. Railway auto-detects Python and deploys!

### Step 3 — Add Environment Variables
In Railway dashboard → your project → **Variables**, add:
```
BOT_TOKEN = your_telegram_bot_token
ADMIN_KEY = your_secret_admin_password
```

### Step 4 — Get your API URL
Railway gives you a URL like:
```
https://leaguex-backend-production.up.railway.app
```

---

## Connect Mini App to Backend

In `index.html`, add at the top of the `<script>` section:
```js
const API_URL = 'https://your-railway-url.railway.app';

// Call after each tap batch:
async function syncToServer() {
  await fetch(API_URL + '/user/sync', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-init-data': tg?.initData || 'dev_mode'
    },
    body: JSON.stringify({
      coins: state.coins,
      total_coins: state.totalCoins,
      total_taps: state.totalTaps,
      energy: state.energy,
      streak: state.streak,
      best_streak: state.bestStreak,
      last_claim: state.lastClaimDate,
      wallet_address: state.walletAddress
    })
  });
}
```

---

## Admin Dashboard
Open `admin.html` in your browser.
- Enter your Railway API URL
- Enter your ADMIN_KEY
- Full access to stats, users, transactions, and tools
