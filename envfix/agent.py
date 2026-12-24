"""Outbound-only EnvFix local agent for reporting local Ollama availability."""
import argparse
import json
import os
import platform
import time
import urllib.error
import urllib.request
from pathlib import Path


def _config_path() -> Path:
    if os.name == "nt" and os.environ.get("APPDATA"):
        root = Path(os.environ["APPDATA"]) / "EnvFix"
    else:
        root = Path.home() / ".config" / "envfix"
    return root / "agent.json"


def _save_config(data):
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _load_config():
    path = _config_path()
    if not path.exists():
        raise RuntimeError("No local agent pairing found. Pair this device first.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data.get("api_url") or not data.get("agent_token"):
        raise RuntimeError("Local agent configuration is invalid. Pair this device again.")
    return data


MAX_HTTP_RESPONSE_BYTES = 2 * 1024 * 1024


def _read_limited_response(response, max_bytes=MAX_HTTP_RESPONSE_BYTES):
    """Bound response memory even when a local or remote server omits Content-Length."""
    declared = response.headers.get("Content-Length")
    if declared:
        try:
            declared_size = int(declared)
        except (TypeError, ValueError):
            declared_size = None
        if declared_size is not None and declared_size > max_bytes:
            raise ValueError("HTTP response exceeded EnvFix's 2 MB safety limit")
    raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("HTTP response exceeded EnvFix's 2 MB safety limit")
    return raw


def _request(url, method="GET", payload=None, token=None, timeout=10):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    with opener.open(request, timeout=timeout) as response:
        return json.loads(_read_limited_response(response).decode("utf-8"))


def _validate_api_url(value):
    from urllib.parse import urlparse
    parsed = urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Enter a valid HTTP(S) API URL.")
    if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("The local agent requires HTTPS for non-local API servers.")
    return value.rstrip("/")


def _ollama_inventory():
    try:
        result = _request("http://127.0.0.1:11434/api/tags", timeout=3)
        models = result.get("models", [])
        names = []
        for item in models[:100]:
            name = item.get("name") if isinstance(item, dict) else None
            if isinstance(name, str) and name.strip():
                names.append(name.strip()[:120])
        return True, names
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False, []



def _ollama_chat(job):
    messages = []
    if job.get("system_prompt"):
        messages.append({"role": "system", "content": job["system_prompt"]})
    messages.append({"role": "user", "content": job["prompt"]})
    response = _request("http://127.0.0.1:11434/api/chat", method="POST",
        payload={"model": job["model"], "messages": messages, "stream": False,
                 "options": {"num_predict": int(job["max_output_tokens"])}},
        timeout=180)
    message = response.get("message") if isinstance(response, dict) else None
    output = message.get("content") if isinstance(message, dict) else None
    if not isinstance(output, str):
        raise RuntimeError("Ollama returned an invalid chat response.")
    return output[:64000], int(response.get("prompt_eval_count") or 0), int(response.get("eval_count") or 0)


def _process_one_inference(api_url, token):
    try:
        claimed = _request(api_url + "/local-agents/inference/next", token=token, timeout=10)
        job = claimed.get("request") if isinstance(claimed, dict) else None
        if not job:
            return False
        try:
            output, prompt_tokens, completion_tokens = _ollama_chat(job)
            result = {"output": output, "error": "", "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
        except Exception as exc:
            result = {"output": "", "error": ("Local Ollama inference failed: " + str(exc))[:500]}
        _request(api_url + "/local-agents/inference/" + job["id"] + "/result",
                 method="POST", token=token, payload=result, timeout=15)
        print("Processed local inference request", job["id"], "using", job["model"])
        return True
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError("Agent credential was rejected or revoked. Pair this device again.") from exc
        print("Inference relay returned HTTP", exc.code)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        print("Inference relay unavailable:", exc)
    return False


def pair_command(args):
    api_url = _validate_api_url(args.api_url)
    result = _request(api_url + "/local-agents/pair", method="POST", payload={
        "pairing_code": args.code.strip(),
        "name": args.name or platform.node() or "Local computer",
        "platform": platform.system().lower(),
    })
    _save_config({
        "api_url": api_url, "agent_token": result["agent_token"],
        "agent_id": result["agent_id"], "workspace_id": result["workspace_id"],
    })
    print("Paired with EnvFix. The one-time pairing code has been consumed.")
    print("Credential saved to:", _config_path())
    print("Run envfix-agent run to start local Ollama health reporting.")


def run_command(args):
    config = _load_config()
    api_url = _validate_api_url(config["api_url"])
    interval = max(15, min(int(args.interval), 300))
    print("EnvFix local agent running. Press Ctrl+C to stop.")
    last_heartbeat = 0
    while True:
        now = time.monotonic()
        if now - last_heartbeat >= interval:
            reachable, models = _ollama_inventory()
            try:
                _request(api_url + "/local-agents/heartbeat", method="POST", token=config["agent_token"],
                         payload={"ollama_reachable": reachable, "models": models, "agent_version": "0.2.0"})
                state = ", ".join(models[:4]) if models else ("Ollama available, no models found" if reachable else "Ollama offline")
                print("Heartbeat sent —", state)
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    raise RuntimeError("Agent credential was rejected or revoked. Pair this device again.") from exc
                print("EnvFix API returned HTTP", exc.code)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                print("Could not reach EnvFix API:", exc)
            last_heartbeat = now
        _process_one_inference(api_url, config["agent_token"])
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(prog="envfix-agent", description="Secure outbound local Ollama connector for EnvFix.")
    commands = parser.add_subparsers(dest="command", required=True)
    pair = commands.add_parser("pair", help="Pair this computer using a one-time workspace code.")
    pair.add_argument("--url", dest="api_url", required=True, help="EnvFix API base URL (HTTPS required remotely).")
    pair.add_argument("--code", required=True, help="One-time code created by a workspace admin.")
    pair.add_argument("--name", help="Friendly device name.")
    pair.set_defaults(func=pair_command)
    run = commands.add_parser("run", help="Send periodic Ollama health and model inventory.")
    run.add_argument("--interval", type=int, default=30, help="Heartbeat interval in seconds (15–300).")
    run.set_defaults(func=run_command)
    args = parser.parse_args()
    try:
        args.func(args)
    except (RuntimeError, ValueError, urllib.error.HTTPError) as exc:
        parser.exit(1, "envfix-agent: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
