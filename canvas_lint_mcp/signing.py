from __future__ import annotations
from pathlib import Path
from typing import Tuple
import os, hmac, hashlib, json


def _key_path() -> Path:
    env = (os.environ.get('CONFIG_GUARD_KEY') or '').strip()
    if env:
        return Path(os.path.expanduser(env)).resolve()
    return Path(os.path.expanduser('~/.unity/config_guard.key')).resolve()


def _load_key() -> Tuple[bytes, str]:
    p = _key_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        key = os.urandom(32)
        p.write_bytes(key)
        try:
            os.chmod(p, 0o600)
        except Exception:
            pass
    key = p.read_bytes()
    return key, hashlib.sha256(key).hexdigest()[:12]


def _sidecar_path(cfg: Path) -> Path:
    return cfg.with_suffix(cfg.suffix + '.sig.json')


def sign_hmac(cfg: Path, payload: bytes, reason: str, prev_sig_hash: str = '') -> None:
    key, kid = _load_key()
    mac = hmac.new(key, payload, hashlib.sha256).hexdigest()
    sidecar = {
        'alg': 'HMAC-SHA256',
        'version': 'v1',
        'key_id': kid,
        'hmac': mac,
        'reason': reason,
        'prev_sig_hash': prev_sig_hash,
    }
    _sidecar_path(cfg).write_text(json.dumps(sidecar, ensure_ascii=False, indent=2), encoding='utf-8')


def verify_hmac(cfg: Path, payload: bytes) -> Tuple[bool, str]:
    sc = _sidecar_path(cfg)
    if not sc.exists():
        return False, f'Missing signature sidecar: {sc.name}'
    try:
        data = json.loads(sc.read_text(encoding='utf-8'))
    except Exception:
        return False, 'Invalid signature sidecar format'
    if data.get('alg') != 'HMAC-SHA256':
        return False, 'Unsupported signature algorithm'
    key, _ = _load_key()
    expected = hmac.new(key, payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(data.get('hmac', ''))):
        return False, 'HMAC mismatch'
    return True, ''

