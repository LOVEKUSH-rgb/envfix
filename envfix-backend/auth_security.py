"""Password hashing and HMAC-signed access tokens."""
import base64, hashlib, hmac, json, os, secrets, time

_configured_secret = os.environ.get("ENVFIX_AUTH_SECRET")
_environment = os.environ.get("ENVFIX_ENV", "development").strip().lower()
if _environment == "production" and not _configured_secret:
    raise RuntimeError("ENVFIX_AUTH_SECRET must be configured in production")
if _configured_secret and len(_configured_secret.encode("utf-8")) < 32:
    raise RuntimeError("ENVFIX_AUTH_SECRET must contain at least 32 bytes")
_SECRET = _configured_secret or secrets.token_bytes(32)
_ITERATIONS = 310000
_MIN_VERIFY_ITERATIONS = 100000
_MAX_VERIFY_ITERATIONS = 1000000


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
        rounds = int(iterations)
        salt_bytes = _unb64(salt)
        expected_bytes = _unb64(expected)
        if (algorithm != "pbkdf2_sha256"
                or not _MIN_VERIFY_ITERATIONS <= rounds <= _MAX_VERIFY_ITERATIONS
                or len(salt_bytes) != 16
                or len(expected_bytes) != 32):
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt_bytes, rounds)
        return hmac.compare_digest(actual, expected_bytes)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id, expires_in=86400, auth_version=0):
    payload = _b64(json.dumps({
        "sub": str(user_id),
        "exp": int(time.time()) + expires_in,
        "ver": int(auth_version),
    }, separators=(",", ":")).encode())
    secret = _SECRET if isinstance(_SECRET, bytes) else _SECRET.encode()
    signature = _b64(hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest())
    return payload + "." + signature


def _read_access_token_data(token):
    try:
        payload, supplied = token.split(".", 1)
        secret = _SECRET if isinstance(_SECRET, bytes) else _SECRET.encode()
        expected = _b64(hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, supplied):
            return None
        data = json.loads(_unb64(payload))
        if int(data["exp"]) <= int(time.time()):
            return None
        return data
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def read_access_token(token):
    data = _read_access_token_data(token)
    if data is None:
        return None
    try:
        return int(data["sub"])
    except (ValueError, TypeError, KeyError):
        return None


def read_access_token_version(token):
    data = _read_access_token_data(token)
    if data is None:
        return None
    try:
        return int(data.get("ver", 0))
    except (ValueError, TypeError):
        return None
