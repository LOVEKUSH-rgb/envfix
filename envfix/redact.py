import re

from typing import Tuple

def redact_secrets_with_count(text: str) -> Tuple[str, int]:
    """
    Scans a string and replaces detected secrets with [REDACTED:...] placeholders.
    Returns a tuple of (redacted_text, count_of_redactions).
    """
    if not text:
        return text, 0
    
    count = 0

    # 1. AWS Access Keys
    text, n = re.subn(r'(?:AKIA|ASIA)[0-9A-Z]{16}', '[REDACTED:AWS_KEY]', text)
    count += n

    # 1b. Common provider and platform token prefixes, even without a nearby key name.
    text, n = re.subn(
        r'(?i)\b(?:sk[-_](?:(?:proj|ant|live|test)[-_])?[A-Za-z0-9_-]{16,}|rk[-_](?:live|test)[-_][A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{16,}|AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,}|whsec_[A-Za-z0-9]{16,})\b',
        '[REDACTED:API_TOKEN]',
        text
    )
    count += n

    # 2. JWT Tokens (eyJ...)
    # JWTs are 3 parts separated by dots. First part is usually eyJ.
    text, n = re.subn(
        r'eyJ[A-Za-z0-9-_=]+\.[A-Za-z0-9-_=]+\.?[A-Za-z0-9-_.+/=]*',
        '[REDACTED:JWT]',
        text
    )
    count += n

    # 3. Database URLs
    # postgres://user:pass@host:port/db -> postgres://[REDACTED_CREDENTIALS]@host:port/db
    # mysql://, mongodb://, mongodb+srv://
    # We use a callable to replace only the user:pass group while preserving the rest.
    def db_replacer(match: re.Match) -> str:
        protocol = match.group(1)
        host_and_rest = match.group(4)
        return f"{protocol}://[REDACTED_CREDENTIALS]@{host_and_rest}"
    
    text, n = re.subn(
        r'(?i)(postgres|postgresql|mysql|mongodb(?:\+srv)?|sqlite)://([^:/?#\s]+):([^/?#\s]+)@(\S+)',
        db_replacer,
        text
    )
    count += n

    # 4. Private Keys
    text, n = re.subn(
        r'-----BEGIN.*?PRIVATE KEY-----.*?-----END.*?PRIVATE KEY-----',
        '[REDACTED:PRIVATE_KEY]',
        text,
        flags=re.DOTALL
    )
    count += n

    # 5. Generic high-entropy strings
    # Match common environment-variable suffixes, including namespaced keys such as
    # OPENAI_API_KEY, AWS_SECRET_ACCESS_KEY, STRIPE_SECRET_KEY, and GITHUB_TOKEN.
    def generic_replacer(match: re.Match) -> str:
        var_name = match.group(1)
        separator = match.group(2)
        quote = match.group(3) or ""
        return f"{var_name}{separator}{quote}[REDACTED:SECRET]{quote}"

    text, n = re.subn(
        r'(?i)\b([A-Z0-9_]*(?:API[_-]?KEY|SECRET(?:[_-]?KEY)?|ACCESS[_-]?(?:KEY|TOKEN)|REFRESH[_-]?TOKEN|AUTH(?:ORIZATION)?[_-]?(?:KEY|TOKEN)|TOKEN|PASSWORD|CREDENTIALS?|PRIVATE[_-]?KEY))\b(\s*[:=]\s*)([\'"]?)([A-Za-z0-9._~+/=-]{16,})\3',
        generic_replacer,
        text
    )
    count += n

    # Authorization headers often carry opaque bearer tokens rather than JWTs.
    text, n = re.subn(
        r'(?i)(\bBearer\s+)[A-Za-z0-9._~+/=-]{16,}',
        r'\1[REDACTED:BEARER_TOKEN]',
        text
    )
    count += n

    return text, count


def redact_secrets(text: str) -> str:
    """
    Scans a string and replaces detected secrets with [REDACTED:...] placeholders.
    This is best-effort pattern matching to prevent accidental leakage.
    """
    return redact_secrets_with_count(text)[0]
