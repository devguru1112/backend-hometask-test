from fastapi import APIRouter, Depends, HTTPException, Header, Request
from fastapi.responses import JSONResponse
from . import models
from .db import get_db
import os
import hmac
import hashlib
from sqlalchemy.orm import Session
from .schemas import LoginRequest, TokenResponse, EarnRequest, EventRequest, BalanceResponse, EventOut
from .auth import create_token, decode_token
from typing import List, Optional
import uuid
from datetime import datetime, timezone
import json

router = APIRouter()


def get_current_user(authorization: Optional[str] = Header(None)):
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing authorization header")
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid auth header")
    token = parts[1]
    data = decode_token(token)
    if not data:
        raise HTTPException(status_code=401, detail="Invalid token")
    return data.get("sub")


def check_idempotency(db: Session, key: Optional[str], user_id: Optional[str], op: str):
    if not key:
        return None
    exist = db.query(models.IdempotencyKey).filter(models.IdempotencyKey.key == key, models.IdempotencyKey.op == op).first()
    if exist:
        return exist.response_body
    return None


def save_idempotency(db: Session, key: str, user_id: Optional[str], op: str, response_body):
    it = models.IdempotencyKey(key=key, user_id=user_id, op=op, response_body=response_body)
    db.add(it)
    db.commit()


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    # simple register or return token for given userId
    user_id = req.userId or str(uuid.uuid4())
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        user = models.User(id=user_id, username=req.username)
        db.add(user)
        db.commit()
    token = create_token(user_id)
    return {"token": token}


@router.post("/earn")
def earn(req: EarnRequest, db: Session = Depends(get_db), user_id: str = Depends(get_current_user), idempotency_key: Optional[str] = Header(None)):
    # idempotency check
    prev = check_idempotency(db, idempotency_key, user_id, "earn")
    if prev:
        return prev

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    cents = int(round(req.amount * 100))
    user.balance_cents = (user.balance_cents or 0) + cents
    event = models.Event(user_id=user_id, type="earn", payload={"reason": req.reason}, amount_cents=cents)
    db.add(event)
    db.add(user)
    db.commit()
    resp = {"balance": (user.balance_cents or 0) / 100.0, "event_id": event.id}
    if idempotency_key:
        save_idempotency(db, idempotency_key, user_id, "earn", resp)
    return resp


@router.post("/event")
def post_event(req: EventRequest, db: Session = Depends(get_db), user_id: str = Depends(get_current_user), idempotency_key: Optional[str] = Header(None)):
    prev = check_idempotency(db, idempotency_key, user_id, "event")
    if prev:
        return prev

    cents = int(round(req.amount * 100)) if req.amount is not None else None
    event = models.Event(user_id=user_id, type=req.eventType, payload=req.payload, amount_cents=cents)
    db.add(event)
    db.commit()
    resp = {"event_id": event.id}
    if idempotency_key:
        save_idempotency(db, idempotency_key, user_id, "event", resp)
    return resp


@router.get("/balance", response_model=BalanceResponse)
def get_balance(db: Session = Depends(get_db), user_id: str = Depends(get_current_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    return {"balance": (user.balance_cents or 0) / 100.0}


@router.get("/events", response_model=List[EventOut])
def get_events(limit: int = 100, offset: int = 0, db: Session = Depends(get_db), user_id: str = Depends(get_current_user)):
    rows = db.query(models.Event).filter(models.Event.user_id == user_id).order_by(models.Event.created_at.desc()).offset(offset).limit(limit).all()
    out = []
    for r in rows:
        out.append({"id": r.id, "type": r.type, "payload": r.payload, "amount": (r.amount_cents/100.0) if r.amount_cents else None, "created_at": r.created_at})
    return out


@router.get("/stats")
def stats(limit: int = 100, offset: int = 0, userId: Optional[str] = None, start_date: Optional[str] = None, end_date: Optional[str] = None, db: Session = Depends(get_db), user_id: Optional[str] = Depends(get_current_user)):
    # optional filters and user scope
    from sqlalchemy import func
    q = db.query(models.Event.type, func.count(models.Event.id)).group_by(models.Event.type)
    # determine target user
    target = userId or user_id
    if target:
        q = q.filter(models.Event.user_id == target)
    if start_date:
        q = q.filter(models.Event.created_at >= start_date)
    if end_date:
        q = q.filter(models.Event.created_at <= end_date)

    # pagination
    q = q.offset(offset).limit(limit)
    q = q.all()
    return {"counts": {t: c for t, c in q}}


@router.post("/af/postback")
async def af_postback(request: Request, af_signature: Optional[str] = Header(None), db: Session = Depends(get_db)):
    # read raw body
    raw = await request.body()
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    # verify signature
    secret = os.environ.get('AF_SECRET', 'af_test_secret')
    computed = hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
    if not af_signature or not hmac.compare_digest(computed, af_signature):
        raise HTTPException(status_code=401, detail='invalid_af_signature')

    # parse json safely
    try:
        obj = json.loads(raw.decode('utf-8')) if raw else {}
    except Exception:
        obj = {}

    af = models.AfRaw(payload=obj)
    db.add(af)
    db.commit()

    return {"status": "ok", "id": af.id}


@router.get("/track")
def track(request: Request, character: Optional[str] = None):
    # persist to a simple file for demo
    payload = {"ts": datetime.now(timezone.utc).isoformat(), "character": character, "path": str(request.url)}
    with open("data/track_log.jsonl", "a") as f:
        f.write(json.dumps(payload) + "\n")
    return JSONResponse({"status": "ok", "captured": payload})


@router.post("/run-pipeline")
def run_pipeline():
    # quick wrapper to run the ETL script
    import subprocess
    subprocess.Popen(["python", "scripts/process_data.py"]).detach()
    return {"started": True}
