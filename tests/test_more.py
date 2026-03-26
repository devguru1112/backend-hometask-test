import sys
from pathlib import Path
import os
import importlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient


def setup_app(tmp_path):
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'test_app.db'}"
    import app.db as db_mod
    importlib.reload(db_mod)
    import app.main as main_mod
    importlib.reload(main_mod)
    main_mod.startup()
    return main_mod.app


def test_af_postback_signature(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    payload = {"receipt_id": "r_af", "revenue_usd": 1.23}
    import hmac, hashlib, json
    secret = "af_test_secret"
    raw = json.dumps(payload).encode('utf-8')
    sig = hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
    r = client.post('/af/postback', data=raw, headers={'af-signature': sig, 'Content-Type': 'application/json'})
    assert r.status_code == 200


def test_idempotent_earn(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    # create user and token
    r = client.post('/login', json={'userId': 'u_i', 'username': 'i'})
    token = r.json()['token']
    headers = {'Authorization': f'Bearer {token}', 'Idempotency-Key': 'ik-1'}
    r1 = client.post('/earn', json={'amount': 10.0, 'reason': 'bonus'}, headers=headers)
    r2 = client.post('/earn', json={'amount': 10.0, 'reason': 'bonus'}, headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()


def test_stats_filters(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    # create user and token
    r = client.post('/login', json={'userId': 'u_s', 'username': 's'})
    token = r.json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    # post two events
    client.post('/event', json={'eventType': 'click', 'payload': {'a':1}, 'amount':0.0}, headers=headers)
    client.post('/event', json={'eventType': 'view', 'payload': {'b':2}, 'amount':0.0}, headers=headers)
    r = client.get('/stats', headers=headers)
    assert r.status_code == 200
    assert 'click' in r.json().get('counts', {})

# Additional tests for coverage
def test_events_pagination(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    # create user and token
    r = client.post('/login', json={'userId': 'u_p', 'username': 'p'})
    token = r.json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    
    # post multiple events
    for i in range(10):
        client.post('/event', json={'eventType': 'click', 'payload': {'a': i}, 'amount': 0.0}, headers=headers)
    
    # get paginated events
    r = client.get('/events?limit=5&offset=0', headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 5  # Check that 5 events are returned
    # Get next set of paginated events (next 5)
    r = client.get('/events?limit=5&offset=5', headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 5

def test_af_postback_invalid_signature(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    
    # Create invalid payload and signature
    payload = {"receipt_id": "r_invalid", "revenue_usd": 1.23}
    import hmac, hashlib, json
    secret = "af_test_secret"
    raw = json.dumps(payload).encode('utf-8')
    
    # Modify the signature to make it invalid
    sig = "invalidsignature"
    
    # Send POST request with invalid signature
    r = client.post('/af/postback', data=raw, headers={'af-signature': sig, 'Content-Type': 'application/json'})
    assert r.status_code == 401  # Should return unauthorized
    assert r.json()['detail'] == 'invalid_af_signature'

def test_af_postback_empty_payload(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    
    # Create empty payload
    payload = {}
    import hmac, hashlib, json
    secret = "af_test_secret"
    raw = json.dumps(payload).encode('utf-8')
    sig = hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
    
    # Send POST request with empty payload
    r = client.post('/af/postback', data=raw, headers={'af-signature': sig, 'Content-Type': 'application/json'})
    assert r.status_code == 200  # Should process the request
    assert r.json()['status'] == 'ok'


def test_earn_missing_idempotency_key(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    
    # Create user and token
    r = client.post('/login', json={'userId': 'u_missing_ik', 'username': 'user'})
    token = r.json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    
    # Send earn request without Idempotency-Key
    r = client.post('/earn', json={'amount': 10.0, 'reason': 'bonus'}, headers=headers)
    assert r.status_code == 200
    assert "balance" in r.json()  # Should still process the request

def test_balance_invalid_token(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    
    # Send request with an invalid token
    headers = {'Authorization': 'Bearer invalid_token'}
    r = client.get('/balance', headers=headers)
    assert r.status_code == 401  # Should return unauthorized
    assert r.json()['detail'] == 'Invalid token'

def test_balance_missing_authorization(tmp_path):
    app = setup_app(tmp_path)
    client = TestClient(app)
    
    # Send request without Authorization header
    r = client.get('/balance')
    assert r.status_code == 401  # Should return unauthorized
    assert r.json()['detail'] == 'Missing authorization header'

