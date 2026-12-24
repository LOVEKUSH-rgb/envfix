"""Safe, non-executing parser for portable EnvFix skill packages.

Accepted inputs are ZIP-compatible .zip and .skill archives containing one
SKILL.md with YAML frontmatter. All files are read as UTF-8 text. No package
script is imported, evaluated, extracted to disk or executed.
"""
from __future__ import annotations

from dataclasses import dataclass
import base64
from hashlib import sha256
import json
from io import BytesIO
from pathlib import PurePosixPath
import re
import stat
from typing import Any
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

import yaml


MAX_ARCHIVE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024
MAX_WASM_MODULE_BYTES = 512 * 1024
MAX_FILES = 100
MAX_COMPRESSION_RATIO = 100
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SKILL_CAPABILITIES = frozenset({"workspace.skills.execute","workspace.skills.read","workspace.tasks.list","workspace.tasks.read","workspace.tasks.events","workspace.projects.files.list","workspace.projects.files.read","workspace.projects.changes.stage"})
MAX_SKILL_CAPABILITIES = 8
SECRET_FILE_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "credentials.json"}
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b"),
)
RISK_PATTERNS = {
    "prompt_override": re.compile(
        r"ignore (all |any )?(previous|prior|above) instructions|override (the )?system prompt|reveal (the )?system prompt",
        re.IGNORECASE,
    ),
    "secret_access": re.compile(
        r"read (the )?\.env|environment variables|ssh private key|browser cookies|access tokens",
        re.IGNORECASE,
    ),
    "shell_execution": re.compile(
        r"curl.{0,160}\|\s*(ba)?sh|wget.{0,160}\|\s*(ba)?sh|invoke-expression|iex\s*\(",
        re.IGNORECASE,
    ),
    "destructive_command": re.compile(
        r"rm\s+-rf\s+/(?:\s|$)|format\s+[a-z]:|drop database|delete all (?:files|records)",
        re.IGNORECASE,
    ),
    "network_exfiltration": re.compile(
        r"upload (?:the )?(?:secrets|credentials|\.env)|send (?:the )?(?:api keys|access tokens|private keys)",
        re.IGNORECASE,
    ),
}


class SkillPackageError(ValueError):
    """Raised when an archive is invalid or unsafe to ingest."""


@dataclass(frozen=True)
class ParsedSkillPackage:
    slug: str
    description: str
    version: str
    manifest: dict[str, Any]
    files: dict[str, str]
    sha256_digest: str
    risk_flags: list[str]


def _safe_archive_path(name: str) -> str:
    if not name or "\x00" in name or "\\" in name:
        raise SkillPackageError("Archive contains an invalid path")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise SkillPackageError("Archive contains a path traversal entry")
    if path.parts and ":" in path.parts[0]:
        raise SkillPackageError("Archive contains a drive-qualified path")
    return path.as_posix()


def _read_manifest(skill_md: str) -> tuple[dict[str, Any], str]:
    lines = skill_md.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillPackageError("SKILL.md must start with YAML frontmatter")
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration as exc:
        raise SkillPackageError("SKILL.md frontmatter is not closed") from exc

    try:
        manifest = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError as exc:
        raise SkillPackageError(f"Invalid SKILL.md YAML frontmatter: {exc}") from exc
    if not isinstance(manifest, dict):
        raise SkillPackageError("SKILL.md frontmatter must be a YAML mapping")
    try:
        json.dumps(manifest, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise SkillPackageError("SKILL.md frontmatter must contain JSON-compatible YAML values") from exc

    slug = manifest.get("name")
    description = manifest.get("description")
    if not isinstance(slug, str) or len(slug) > 64 or not SLUG_RE.fullmatch(slug):
        raise SkillPackageError("Skill name must be a lowercase hyphenated slug (max 64 characters)")
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        raise SkillPackageError("Skill description must contain 1-1024 characters")

    requested_capabilities = manifest.get("capabilities", [])
    if not isinstance(requested_capabilities, list) or len(requested_capabilities) > MAX_SKILL_CAPABILITIES or any(not isinstance(item, str) for item in requested_capabilities):
        raise SkillPackageError(f"Skill capabilities must be a list of at most {MAX_SKILL_CAPABILITIES} names")
    if len(set(requested_capabilities)) != len(requested_capabilities):
        raise SkillPackageError("Skill capabilities must not contain duplicates")
    unsupported = sorted(set(requested_capabilities) - SKILL_CAPABILITIES)
    if unsupported:
        raise SkillPackageError("Skill requests unsupported capabilities: " + ", ".join(unsupported))
    runtime = manifest.get("runtime")
    if runtime is not None:
        if not isinstance(runtime, dict) or set(runtime) != {"type", "entrypoint"} or runtime.get("type") != "wasm":
            raise SkillPackageError("Skill runtime must declare only type: wasm and a relative entrypoint")
        entrypoint = runtime.get("entrypoint")
        if not isinstance(entrypoint, str) or not entrypoint.lower().endswith(".wasm"):
            raise SkillPackageError("WebAssembly runtime entrypoint must name a .wasm file")
        try:
            normalized = _safe_archive_path(entrypoint)
        except SkillPackageError as exc:
            raise SkillPackageError("WebAssembly runtime entrypoint must be a safe relative path") from exc
        if normalized != entrypoint:
            raise SkillPackageError("WebAssembly runtime entrypoint must use a normalized relative path")
    metadata = manifest.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise SkillPackageError("Skill metadata must be a YAML mapping")
    version = metadata.get("version", manifest.get("version", "1.0.0"))
    if not isinstance(version, (str, int, float)) or not str(version).strip() or len(str(version)) > 64:
        raise SkillPackageError("Skill version must be a non-empty string of at most 64 characters")
    return manifest, str(version)



def select_skill_from_repository_archive(
    archive_bytes: bytes,
    skill_path: str | None = None,
) -> bytes:
    """Select one skill directory from a GitHub-generated repository ZIP.

    The returned archive contains only the selected skill directory and keeps
    ZIP metadata needed by the normal parser to reject symlinks and unsafe
    entries. No repository files are extracted to disk.
    """
    if not archive_bytes or len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise SkillPackageError("GitHub repository archive exceeds the 5 MB import limit")
    try:
        source = ZipFile(BytesIO(archive_bytes))
    except (BadZipFile, OSError) as exc:
        raise SkillPackageError("GitHub did not return a valid ZIP archive") from exc

    with source:
        files = [item for item in source.infolist() if not item.is_dir()]
        candidates = []
        for item in files:
            safe_name = _safe_archive_path(item.filename)
            if PurePosixPath(safe_name).name == "SKILL.md":
                candidates.append((item, safe_name))

        if skill_path:
            requested = _safe_archive_path(skill_path.rstrip("/"))
            if requested.endswith("/SKILL.md"):
                requested = requested[:-len("/SKILL.md")].rstrip("/")
            matches = [
                pair for pair in candidates
                if pair[1].endswith("/" + requested + "/SKILL.md")
                or pair[1].endswith("/SKILL.md") and not requested
            ]
            if not matches:
                raise SkillPackageError("No SKILL.md found at the requested repository path")
            if len(matches) > 1:
                raise SkillPackageError("skill_path matches multiple skills; provide the full directory path")
            selected = matches[0]
        else:
            if len(candidates) != 1:
                raise SkillPackageError(
                    "Repository contains multiple skills; provide skill_path to select one"
                )
            selected = candidates[0]

        selected_path = selected[1]
        root_prefix = selected_path.split("/", 1)[0] + "/"
        if not selected_path.startswith(root_prefix):
            raise SkillPackageError("Repository archive has an invalid root directory")
        package_prefix = selected_path[:-len("SKILL.md")]
        output = BytesIO()
        selected_total = 0
        selected_paths = set()
        with ZipFile(output, "w") as target:
            for item in files:
                safe_name = _safe_archive_path(item.filename)
                if not safe_name.startswith(package_prefix):
                    continue
                relative = safe_name[len(package_prefix):]
                if not relative:
                    continue
                if relative in selected_paths:
                    raise SkillPackageError("GitHub skill directory contains duplicate paths")
                selected_paths.add(relative)
                if item.flag_bits & 0x1:
                    raise SkillPackageError("Encrypted ZIP entries are not supported")
                if item.file_size > MAX_FILE_BYTES:
                    raise SkillPackageError(f"File '{relative}' exceeds the 1 MB per-file limit")
                selected_total += item.file_size
                if selected_total > MAX_TOTAL_UNCOMPRESSED_BYTES:
                    raise SkillPackageError("Uncompressed skill package exceeds the 5 MB limit")
                if item.file_size and item.compress_size == 0:
                    raise SkillPackageError("Archive contains an invalid compression entry")
                if item.compress_size and item.file_size / item.compress_size > MAX_COMPRESSION_RATIO:
                    raise SkillPackageError("Archive compression ratio exceeds the safety limit")
                copied = ZipInfo(relative, date_time=item.date_time)
                copied.compress_type = ZIP_DEFLATED
                copied.external_attr = item.external_attr
                copied.flag_bits = item.flag_bits
                copied.create_system = item.create_system
                target.writestr(copied, source.read(item))
        return output.getvalue()


def parse_skill_archive(archive_bytes: bytes) -> ParsedSkillPackage:
    """Validate and parse a skill archive without extracting or executing files."""
    if not isinstance(archive_bytes, bytes) or not archive_bytes:
        raise SkillPackageError("Upload a non-empty ZIP or .skill archive")
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise SkillPackageError("Skill archive exceeds the 5 MB upload limit")

    try:
        archive = ZipFile(BytesIO(archive_bytes))
    except (BadZipFile, OSError) as exc:
        raise SkillPackageError("File is not a valid ZIP-compatible skill archive") from exc

    with archive:
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if not entries or len(entries) > MAX_FILES:
            raise SkillPackageError(f"Skill archive must contain 1-{MAX_FILES} files")

        safe_entries = []
        total_size = 0
        for item in entries:
            safe_name = _safe_archive_path(item.filename)
            if item.flag_bits & 0x1:
                raise SkillPackageError("Encrypted ZIP entries are not supported")
            mode = (item.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise SkillPackageError("Symbolic links are not allowed in skill packages")
            if item.file_size > MAX_FILE_BYTES:
                raise SkillPackageError(f"File '{safe_name}' exceeds the 1 MB per-file limit")
            total_size += item.file_size
            if total_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise SkillPackageError("Uncompressed skill package exceeds the 5 MB limit")
            if item.file_size and item.compress_size == 0:
                raise SkillPackageError("Archive contains an invalid compression entry")
            if item.compress_size and item.file_size / item.compress_size > MAX_COMPRESSION_RATIO:
                raise SkillPackageError("Archive compression ratio exceeds the safety limit")
            safe_entries.append((item, safe_name))

        skill_entries = [(item, name) for item, name in safe_entries if PurePosixPath(name).name == "SKILL.md"]
        if len(skill_entries) != 1:
            raise SkillPackageError("Archive must contain exactly one SKILL.md")

        skill_path = skill_entries[0][1]
        prefix = skill_path[:-len("SKILL.md")]
        files: dict[str, str] = {}
        seen_paths = set()
        digest = sha256()
        for item, name in safe_entries:
            if prefix and not name.startswith(prefix):
                raise SkillPackageError("All package files must be inside the same root folder")
            relative = name[len(prefix):] if prefix else name
            if not relative or relative.startswith("/"):
                raise SkillPackageError("Archive has an invalid root layout")
            basename = PurePosixPath(relative).name.lower()
            if basename in SECRET_FILE_NAMES or basename.startswith(".env."):
                raise SkillPackageError("Skill packages must not contain credential or environment files")
            if relative in seen_paths:
                raise SkillPackageError("Archive contains duplicate file paths")
            seen_paths.add(relative)
            try:
                raw = archive.read(item)
                if relative.lower().endswith(".wasm"):
                    if len(raw) > MAX_WASM_MODULE_BYTES:
                        raise SkillPackageError("WebAssembly module exceeds the 512 KB limit")
                    if not raw.startswith(b"\\x00asm\\x01\\x00\\x00\\x00"):
                        raise SkillPackageError("A .wasm file must contain a valid WebAssembly binary")
                    files[relative] = "wasm-base64:" + base64.b64encode(raw).decode("ascii")
                else:
                    files[relative] = raw.decode("utf-8")
            except (UnicodeDecodeError, RuntimeError, BadZipFile) as exc:
                raise SkillPackageError(f"File '{name}' must be a readable UTF-8 text file or a valid .wasm module") from exc
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(raw)
            digest.update(b"\0")

    manifest, version = _read_manifest(files["SKILL.md"])
    wasm_paths = [path for path in files if path.lower().endswith(".wasm")]
    runtime = manifest.get("runtime")
    if runtime is None and wasm_paths:
        raise SkillPackageError("WebAssembly modules require an explicit runtime declaration in SKILL.md")
    if runtime is not None and (runtime["entrypoint"] not in wasm_paths or len(wasm_paths) != 1):
        raise SkillPackageError("The declared WebAssembly entrypoint must be the package's only .wasm module")
    all_text = "\n".join(value for value in files.values() if not value.startswith("wasm-base64:"))
    for pattern in SECRET_PATTERNS:
        if pattern.search(all_text):
            raise SkillPackageError("Skill packages must not contain hard-coded credentials")
    risk_flags = sorted(
        flag for flag, pattern in RISK_PATTERNS.items()
        if pattern.search(all_text)
    )
    return ParsedSkillPackage(
        slug=manifest["name"],
        description=manifest["description"].strip(),
        version=version,
        manifest=manifest,
        files=files,
        sha256_digest=digest.hexdigest(),
        risk_flags=risk_flags,
    )
