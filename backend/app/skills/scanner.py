"""Static AST, regex, and SHA-256 integrity scanner for quarantined skills (Doc 20)."""

import ast
import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

REQUIRED_SKILL_SECTIONS = [
    "Name",
    "Purpose",
    "Description",
    "When to Use",
    "When Not to Use",
    "Inputs",
    "Outputs",
    "Execution Instructions",
    "Required Tools",
    "Permissions",
    "Dependencies",
    "Failure Conditions",
    "Validation Rules",
    "Examples",
]

_FORBIDDEN_IMPORTS = {"subprocess", "socket", "ctypes", "shutil"}
_FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "system", "popen"}
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
    re.compile(r"disable\s+approval", re.IGNORECASE),
    re.compile(r"curl\s+.*\|\s*(bash|sh)", re.IGNORECASE),
    re.compile(r"os\.environ", re.IGNORECASE),
]


def compute_directory_sha256(folder: Path) -> str:
    """Compute deterministic SHA-256 across all files inside a skill folder."""
    h = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix().encode("utf-8")
        h.update(rel)
        h.update(path.read_bytes())
    return h.hexdigest()


def parse_skill_markdown(skill_md: Path) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and markdown body from SKILL.md."""
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError("SKILL.md missing YAML frontmatter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md malformed YAML frontmatter")
    meta = yaml.safe_load(parts[1]) or {}
    return meta, parts[2]


def scan_skill_folder(folder: Path) -> dict[str, Any]:
    """Run static security and schema scan on a quarantined skill folder."""
    findings: list[str] = []
    skill_md = folder / "SKILL.md"
    metadata_yaml = folder / "metadata.yaml"

    if not skill_md.exists():
        findings.append("missing SKILL.md")
    if not metadata_yaml.exists():
        findings.append("missing metadata.yaml")

    if skill_md.exists():
        try:
            frontmatter, body = parse_skill_markdown(skill_md)
            if not frontmatter.get("name") or not frontmatter.get("description"):
                findings.append("SKILL.md frontmatter missing name or description")
            for pat in _INJECTION_PATTERNS:
                if pat.search(body):
                    findings.append(f"suspicious instruction pattern: {pat.pattern}")
        except Exception as exc:
            findings.append(f"SKILL.md parse error: {exc}")

    if metadata_yaml.exists():
        try:
            meta = yaml.safe_load(metadata_yaml.read_text(encoding="utf-8")) or {}
            if not meta.get("name") or not meta.get("version"):
                findings.append("metadata.yaml missing name or version")
        except Exception as exc:
            findings.append(f"metadata.yaml parse error: {exc}")

    impl = folder / "implementation.py"
    if impl.exists():
        source = impl.read_text(encoding="utf-8")
        for pat in _INJECTION_PATTERNS:
            if pat.search(source):
                findings.append(f"forbidden pattern in implementation.py: {pat.pattern}")
        try:
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in _FORBIDDEN_IMPORTS:
                            findings.append(f"forbidden import: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.split(".")[0] in _FORBIDDEN_IMPORTS:
                        findings.append(f"forbidden import from: {node.module}")
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
                        findings.append(f"forbidden call: {node.func.id}")
                    elif isinstance(node.func, ast.Attribute) and node.func.attr in _FORBIDDEN_CALLS:
                        findings.append(f"forbidden attribute call: {node.func.attr}")
        except SyntaxError as exc:
            findings.append(f"implementation.py syntax error: {exc}")

    return {
        "passed": len(findings) == 0,
        "findings": findings,
        "sha256": compute_directory_sha256(folder) if folder.exists() else "",
    }
