#!/usr/bin/env python3
"""Fail-closed verifier for the curated public repository."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

REQUIRED = [
    "README.md",
    "METHODOLOGY.md",
    "RESUME_BULLET_CERTIFICATION.json",
    "qa/qa_test_results.csv",
    "qa/repository_verification.json",
    "data/source_registry.json",
    "data/market/market_metrics.csv",
    "data/competitors/competitor_matrix.csv",
    "data/commercial/assumptions.csv",
    "data/commercial/pricing_scenarios.csv",
    "data/forecast/scenario_case_summary.csv",
    "data/forecast/monthly_summary.csv",
    "data/forecast/sensitivity_results.csv",
    "sql/01_schema_and_raw.sql",
    "sql/02_transform_and_market.sql",
    "sql/03_commercial_schema.sql",
    "sql/04_forecast.sql",
    "src/runner.py",
    "src/repository_verifier.py",
]
TEXT_SUFFIXES = {".md", ".json", ".csv", ".sql", ".py", ".sh", ".txt", ".yml", ".yaml"}
BLOCKED_PATTERNS = {
    "absolute_user_path": re.compile(r"/Users/[A-Za-z0-9._-]+/"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    "aws_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private_key": re.compile(r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    "sql_password_assignment": re.compile(r"(?i)(?:SA_PASSWORD|MSSQL_SA_PASSWORD|password)\s*[=:]\s*['\"][^'\"]+['\"]"),
}

def verify(root: Path) -> dict:
    findings = []
    for rel in REQUIRED:
        findings.append({"test": f"required:{rel}", "passed": (root / rel).is_file()})
    cert_path = root / "RESUME_BULLET_CERTIFICATION.json"
    cert = json.loads(cert_path.read_text(encoding="utf-8")) if cert_path.is_file() else {}
    clauses = cert.get("clauses", [])
    findings.append({"test": "certification_all_pass", "passed": bool(clauses) and all(x.get("status") == "PASS" for x in clauses)})
    findings.append({"test": "certification_status", "passed": cert.get("status") == "PASS"})
    findings.append({"test": "readme_no_dash_glyphs", "passed": (root / "README.md").is_file() and not any(x in (root / "README.md").read_text(encoding="utf-8") for x in ("—", "–"))})
    total = 0
    blocked = []
    oversized = []
    for path in root.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        size = path.stat().st_size
        total += size
        if size > 95 * 1024 * 1024:
            oversized.append(str(path.relative_to(root)))
        if path.suffix.lower() in TEXT_SUFFIXES and size <= 10 * 1024 * 1024:
            text = path.read_text(encoding="utf-8", errors="replace")
            for name, pattern in BLOCKED_PATTERNS.items():
                if pattern.search(text):
                    blocked.append({"file": str(path.relative_to(root)), "pattern": name})
    findings.append({"test": "no_blocked_private_or_credential_patterns", "passed": not blocked, "details": blocked})
    findings.append({"test": "no_file_over_95mb", "passed": not oversized, "details": oversized})
    findings.append({"test": "repository_under_100mb", "passed": total < 100 * 1024 * 1024, "observed_bytes": total})
    status = "PASS" if all(x["passed"] for x in findings) else "FAIL"
    return {"status": status, "repository_bytes": total, "findings": findings}

def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    result = verify(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1

if __name__ == "__main__":
    raise SystemExit(main())
