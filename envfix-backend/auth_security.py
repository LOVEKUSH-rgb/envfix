"""Password hashing and HMAC-signed access tokens."""
import base64, hashlib, hmac, json, os, secrets, time

_SECRET = os.environ.get("ENVFIX_AUTH_SECRET") or secrets.token_bytes(32)
_ITERATIONS = 310000

def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def _unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return "pbkdf2_sha256$" + str(_ITERATIONS) + "$" + _b64(salt) + "$" + _b64(digest)

def verify_password(password, encoded):
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), int(iterations))
        return hmac.compare_digest(actual, _unb64(expected))
    except (ValueError, TypeError):
        return False

def create_access_token(user_id, expires_in=86400):
    payload = _b64(json.dumps({"sub": str(user_id), "exp": int(time.time()) + expires_in},
                              separators=(",", ":")).encode())
    secret = _SECRET if isinstance(_SECRET, bytes) else _SECRET.encode()
    signature = _b64(hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest())
    return payload + "." + signature

def read_access_token(token):
    try:
        payload, supplied = token.split(".", 1)
        secret = _SECRET if isinstance(_SECRET, bytes) else _SECRET.encode()
        expected = _b64(hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, supplied):
            return None
        data = json.loads(_unb64(payload))
        if int(data["exp"]) <= int(time.time()):
            return None
        return int(data["sub"])
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
