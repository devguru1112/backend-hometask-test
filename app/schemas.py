from pydantic import BaseModel
from typing import Optional, Any
from datetime import datetime

class LoginRequest(BaseModel):
    userId: Optional[str]
    username: Optional[str]

class TokenResponse(BaseModel):
    token: str

class EarnRequest(BaseModel):
    amount: float
    reason: Optional[str]

class EventRequest(BaseModel):
    eventType: str
    payload: Optional[Any]
    amount: Optional[float]

class BalanceResponse(BaseModel):
    balance: float

class EventOut(BaseModel):
    id: int
    type: str
    payload: Optional[Any]
    amount: Optional[float]
    created_at: datetime
