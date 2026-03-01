"""
LeagueX Backend API
FastAPI + SQLite
"""

import hashlib
import hmac
import json
import os
from datetime import datetime, date
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import init_db, get_db, User, Referral, Transaction

# ── Config ─────────────────────────────────────────────────────────────────────
BOT_TOKEN   = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
ADMIN_KEY   = os.getenv("ADMIN_KEY", "leaguex_admin_secret_2024")  # change this!
DAILY_REWARDS = [50, 75, 100, 150, 200, 300, 500, 750, 1000, 2000]
MAX_ENERGY  = 500

# ── App ────────────────────────────────────────────────────────────────────────
app = FastAPI(title="LeagueX API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # lock this to your GitHub Pages URL in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def startup():
    init_db()


# ── Telegram Auth ───────────────────────────────────────────────────────────────
def verify_telegram_auth(init_data: str) -> dict:
    """Verify Telegram WebApp initData signature."""
    try:
        parsed = {}
        for part in init_data.split("&"):
            k, v = part.split("=", 1)
            parsed[k] = v

        received_hash = parsed.pop("hash", "")
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(expected, received_hash):
            raise HTTPException(status_code=401, detail="Invalid Telegram auth")

        user_data = json.loads(parsed.get("user", "{}"))
        return user_data
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Auth verification failed")


def get_current_user(
    x_init_data: str = Header(...),
    db: Session = Depends(get_db)
) -> User:
    """Extract and verify user from Telegram initData header."""
    # In development, allow a test user
    if x_init_data == "dev_mode":
        user = db.query(User).filter(User.telegram_id == "dev_123").first()
        if not user:
            user = User(telegram_id="dev_123", username="developer", full_name="Dev User")
            db.add(user); db.commit(); db.refresh(user)
        return user

    tg_user = verify_telegram_auth(x_init_data)
    tid = str(tg_user.get("id"))

    user = db.query(User).filter(User.telegram_id == tid).first()
    if not user:
        user = User(
            telegram_id=tid,
            username=tg_user.get("username", ""),
            full_name=f"{tg_user.get('first_name','')} {tg_user.get('last_name','')}".strip()
        )
        db.add(user); db.commit(); db.refresh(user)

    user.last_seen = datetime.utcnow()
    db.commit()
    return user


def require_admin(x_admin_key: str = Header(...)):
    if x_admin_key != ADMIN_KEY:
        raise HTTPException(status_code=403, detail="Admin access denied")


# ── Schemas ─────────────────────────────────────────────────────────────────────
class TapRequest(BaseModel):
    taps: int

class SyncRequest(BaseModel):
    coins: int
    total_coins: int
    total_taps: int
    energy: int
    streak: int
    best_streak: int
    last_claim: Optional[str] = None
    wallet_address: Optional[str] = None

class WalletRequest(BaseModel):
    wallet_address: str

class AdminGrantRequest(BaseModel):
    telegram_id: str
    amount: int
    note: str = "Admin grant"

class AdminBanRequest(BaseModel):
    telegram_id: str
    banned: bool


# ── User Routes ──────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {"status": "LeagueX API running 🚀"}


@app.get("/user/me")
def get_me(user: User = Depends(get_current_user)):
    return {
        "telegram_id": user.telegram_id,
        "username": user.username,
        "full_name": user.full_name,
        "coins": user.coins,
        "total_coins": user.total_coins,
        "total_taps": user.total_taps,
        "energy": user.energy,
        "level": user.level,
        "streak": user.streak,
        "best_streak": user.best_streak,
        "last_claim": user.last_claim,
        "total_daily": user.total_daily,
        "wallet_address": user.wallet_address,
        "wallet_verified": user.wallet_verified,
        "wallet_bonus_claimed": user.wallet_bonus_claimed,
        "ref_earned": user.ref_earned,
        "created_at": user.created_at,
    }


@app.post("/user/tap")
def record_taps(
    req: TapRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Account banned")
    if req.taps <= 0 or req.taps > 500:
        raise HTTPException(status_code=400, detail="Invalid tap count")

    coins_earned = req.taps
    user.coins += coins_earned
    user.total_coins += coins_earned
    user.total_taps += req.taps
    user.energy = max(0, user.energy - req.taps)
    user.level = compute_level(user.total_coins)

    db.add(Transaction(telegram_id=user.telegram_id, type="tap", amount=coins_earned))
    db.commit()

    return {"coins": user.coins, "total_coins": user.total_coins, "energy": user.energy}


@app.post("/user/sync")
def sync_state(
    req: SyncRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Full state sync from mini app to server."""
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Account banned")

    user.coins = req.coins
    user.total_coins = req.total_coins
    user.total_taps = req.total_taps
    user.energy = req.energy
    user.streak = req.streak
    user.best_streak = req.best_streak
    user.last_claim = req.last_claim
    user.level = compute_level(user.total_coins)

    if req.wallet_address:
        user.wallet_address = req.wallet_address

    db.commit()
    return {"status": "synced"}


# ── Daily Reward ─────────────────────────────────────────────────────────────────

@app.post("/user/daily")
def claim_daily(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    today = date.today().isoformat()

    if user.last_claim == today:
        raise HTTPException(status_code=400, detail="Already claimed today")

    # Check streak continuity
    yesterday = (date.today().replace(day=date.today().day - 1)).isoformat()
    if user.last_claim != yesterday:
        user.streak = 0

    reward = DAILY_REWARDS[min(user.streak, len(DAILY_REWARDS) - 1)]

    # Wallet boost: +50%
    if user.wallet_verified:
        reward = int(reward * 1.5)

    user.coins += reward
    user.total_coins += reward
    user.total_daily += reward
    user.streak += 1
    if user.streak > user.best_streak:
        user.best_streak = user.streak
    user.last_claim = today
    user.level = compute_level(user.total_coins)

    db.add(Transaction(
        telegram_id=user.telegram_id,
        type="daily",
        amount=reward,
        note=f"Day {user.streak} streak"
    ))
    db.commit()

    return {
        "reward": reward,
        "streak": user.streak,
        "coins": user.coins,
        "next_reward": DAILY_REWARDS[min(user.streak, len(DAILY_REWARDS) - 1)]
    }


# ── Referral ─────────────────────────────────────────────────────────────────────

@app.post("/user/referral/{ref_id}")
def apply_referral(
    ref_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if user.referred_by:
        raise HTTPException(status_code=400, detail="Already referred")
    if ref_id == user.telegram_id:
        raise HTTPException(status_code=400, detail="Cannot refer yourself")

    referrer = db.query(User).filter(User.telegram_id == ref_id).first()
    if not referrer:
        raise HTTPException(status_code=404, detail="Referrer not found")

    # Bonus for new user
    user.coins += 250
    user.total_coins += 250
    user.referred_by = ref_id

    # Bonus for referrer
    referrer.coins += 500
    referrer.total_coins += 500
    referrer.ref_earned += 500

    db.add(Referral(referrer_id=ref_id, referred_id=user.telegram_id))
    db.add(Transaction(telegram_id=user.telegram_id, type="referral", amount=250, note="Welcome bonus"))
    db.add(Transaction(telegram_id=ref_id, type="referral", amount=500, note=f"Referred {user.full_name}"))
    db.commit()

    return {"status": "ok", "bonus": 250}


@app.get("/user/referrals")
def get_referrals(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    refs = db.query(Referral).filter(Referral.referrer_id == user.telegram_id).all()
    result = []
    for r in refs:
        referred_user = db.query(User).filter(User.telegram_id == r.referred_id).first()
        result.append({
            "telegram_id": r.referred_id,
            "name": referred_user.full_name if referred_user else "Unknown",
            "joined": r.created_at.isoformat()
        })
    return {"referrals": result, "total": len(result), "earned": user.ref_earned}


# ── Wallet ────────────────────────────────────────────────────────────────────────

@app.post("/user/wallet")
def connect_wallet(
    req: WalletRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    user.wallet_address = req.wallet_address
    user.wallet_verified = True

    bonus = 0
    if not user.wallet_bonus_claimed:
        bonus = 1000
        user.coins += bonus
        user.total_coins += bonus
        user.wallet_bonus_claimed = True
        db.add(Transaction(telegram_id=user.telegram_id, type="wallet_bonus", amount=bonus))

    db.commit()
    return {"status": "connected", "bonus": bonus, "coins": user.coins}


@app.delete("/user/wallet")
def disconnect_wallet(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    user.wallet_address = None
    user.wallet_verified = False
    db.commit()
    return {"status": "disconnected"}


# ── Leaderboard ───────────────────────────────────────────────────────────────────

@app.get("/leaderboard")
def leaderboard(
    limit: int = Query(default=50, le=100),
    db: Session = Depends(get_db)
):
    users = (
        db.query(User)
        .filter(User.is_banned == False)
        .order_by(User.total_coins.desc())
        .limit(limit)
        .all()
    )
    return {
        "leaderboard": [
            {
                "rank": i + 1,
                "telegram_id": u.telegram_id,
                "name": u.full_name or u.username or "Anonymous",
                "coins": u.total_coins,
                "level": u.level,
                "wallet_verified": u.wallet_verified,
                "streak": u.streak,
            }
            for i, u in enumerate(users)
        ]
    }


@app.get("/user/rank")
def my_rank(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    rank = db.query(User).filter(
        User.total_coins > user.total_coins,
        User.is_banned == False
    ).count() + 1
    return {"rank": rank, "total_coins": user.total_coins}


# ── Admin Dashboard ───────────────────────────────────────────────────────────────

@app.get("/admin/stats", dependencies=[Depends(require_admin)])
def admin_stats(db: Session = Depends(get_db)):
    total_users  = db.query(User).count()
    active_today = db.query(User).filter(
        User.last_seen >= datetime.utcnow().replace(hour=0, minute=0, second=0)
    ).count()
    total_taps   = db.query(User).with_entities(
        __import__('sqlalchemy').func.sum(User.total_taps)
    ).scalar() or 0
    total_coins  = db.query(User).with_entities(
        __import__('sqlalchemy').func.sum(User.total_coins)
    ).scalar() or 0
    wallets_connected = db.query(User).filter(User.wallet_verified == True).count()
    total_refs   = db.query(Referral).count()

    return {
        "total_users": total_users,
        "active_today": active_today,
        "total_taps": total_taps,
        "total_coins_earned": total_coins,
        "wallets_connected": wallets_connected,
        "total_referrals": total_refs,
    }


@app.get("/admin/users", dependencies=[Depends(require_admin)])
def admin_users(
    page: int = 1,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    offset = (page - 1) * limit
    users = db.query(User).order_by(User.created_at.desc()).offset(offset).limit(limit).all()
    total = db.query(User).count()
    return {
        "total": total,
        "page": page,
        "users": [
            {
                "telegram_id": u.telegram_id,
                "name": u.full_name,
                "username": u.username,
                "coins": u.coins,
                "total_coins": u.total_coins,
                "total_taps": u.total_taps,
                "level": u.level,
                "streak": u.streak,
                "wallet": u.wallet_address,
                "referred_by": u.referred_by,
                "is_banned": u.is_banned,
                "created_at": u.created_at,
                "last_seen": u.last_seen,
            }
            for u in users
        ]
    }


@app.post("/admin/grant", dependencies=[Depends(require_admin)])
def admin_grant(
    req: AdminGrantRequest,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.telegram_id == req.telegram_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.coins += req.amount
    user.total_coins += req.amount
    db.add(Transaction(
        telegram_id=req.telegram_id,
        type="admin",
        amount=req.amount,
        note=req.note
    ))
    db.commit()
    return {"status": "granted", "new_coins": user.coins}


@app.post("/admin/ban", dependencies=[Depends(require_admin)])
def admin_ban(
    req: AdminBanRequest,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.telegram_id == req.telegram_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_banned = req.banned
    db.commit()
    return {"status": "banned" if req.banned else "unbanned"}


@app.get("/admin/transactions", dependencies=[Depends(require_admin)])
def admin_transactions(
    telegram_id: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    q = db.query(Transaction)
    if telegram_id:
        q = q.filter(Transaction.telegram_id == telegram_id)
    txs = q.order_by(Transaction.created_at.desc()).limit(limit).all()
    return {
        "transactions": [
            {
                "id": t.id,
                "telegram_id": t.telegram_id,
                "type": t.type,
                "amount": t.amount,
                "note": t.note,
                "created_at": t.created_at,
            }
            for t in txs
        ]
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def compute_level(coins: int) -> int:
    thresholds = [0, 1000, 5000, 15000, 50000, 150000, 500000, 2000000]
    lvl = 1
    for i, t in enumerate(thresholds):
        if coins >= t:
            lvl = i + 1
    return lvl
