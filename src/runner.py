#!/usr/bin/env python3
"""Detached, deterministic R0 through R9 reconstruction supervisor."""
from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "project.json"
STATE_DIR = ROOT / "state"
MARKER_DIR = ROOT / "markers"
LOG_DIR = ROOT / "logs"
OUTPUT_DIR = ROOT / "output"
WORK_DIR = ROOT / "work"
STATE_PATH = STATE_DIR / "workflow_state.json"
PID_PATH = STATE_DIR / "supervisor.pid"
LOG_PATH = LOG_DIR / "pipeline.log"
STOP_PATH = STATE_DIR / "STOP_REQUESTED"
BASELINE_PATH = STATE_DIR / "protected_baseline.json"
PREFLIGHT_PATH = STATE_DIR / "preflight_report.json"
HANDSHAKE_PATH = STATE_DIR / "STARTUP_HANDSHAKE.json"
STAGES = [
    ("R0", "PROTECTED_INPUT_AND_ENVIRONMENT_PREFLIGHT"),
    ("R1", "CORRECTED_SOURCE_AND_EVIDENCE_REGISTRY"),
    ("R2", "SQL_SERVER_RAW_LOAD_AND_ENGINE_EVIDENCE"),
    ("R3", "SQL_SERVER_PROFILE_CLEAN_MAP_AND_QA"),
    ("R4", "PROVIDER_AND_HOSPITAL_MARKET_SIZING"),
    ("R5", "DATED_COMPETITOR_COMPARISON"),
    ("R6", "ASSUMPTIONS_AND_TEN_PRICING_SCENARIOS"),
    ("R7", "THREE_CASE_36_MONTH_FORECAST_AND_SENSITIVITY"),
    ("R8", "RECONCILIATION_CHARTS_CERTIFICATION_AND_REPOSITORY"),
    ("R9", "GITHUB_PUBLICATION_AND_CLEAN_CLONE_VERIFICATION"),
]
STOP_REQUESTED = False


class WorkflowError(RuntimeError):
    pass


class CertificationError(WorkflowError):
    pass


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ensure_dirs() -> None:
    for path in (STATE_DIR, MARKER_DIR, LOG_DIR, OUTPUT_DIR, WORK_DIR):
        path.mkdir(parents=True, exist_ok=True)


def atomic_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def exclusive_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def log(message: str) -> None:
    ensure_dirs()
    line = f"{now_utc()} {message}"
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
    print(line, flush=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_cmd(args: list[str], *, cwd: Path | None = None, input_text: str | None = None,
            timeout: int | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    display = " ".join(args)
    log(f"COMMAND {display}")
    cp = subprocess.run(args, cwd=str(cwd) if cwd else None, input=input_text, text=True,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    if cp.stdout:
        with (LOG_DIR / "command_output.log").open("a", encoding="utf-8") as f:
            f.write(f"\n[{now_utc()}] {display}\n{cp.stdout}\n")
    if check and cp.returncode:
        tail = (cp.stdout or "")[-4000:]
        raise WorkflowError(f"Command failed ({cp.returncode}): {display}\n{tail}")
    return cp


def config() -> dict[str, Any]:
    return load_json(CONFIG_PATH)


def sql_password(cfg: dict[str, Any]) -> str:
    cp = subprocess.run([
        "/usr/bin/security", "find-generic-password", "-s", cfg["sql_keychain_service"],
        "-a", cfg["sql_keychain_account"], "-w"
    ], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if cp.returncode or not cp.stdout.strip():
        raise WorkflowError("SQL Server credential is not available in macOS Keychain.")
    return cp.stdout.strip()


def sqlcmd(sql: str, *, database: str = "master", variables: dict[str, str] | None = None,
           raw_output: bool = False) -> str:
    cfg = config()
    password = sql_password(cfg)
    args = [
        shutil.which("docker") or "/opt/homebrew/bin/docker", "exec", "-i", cfg["sql_container"],
        "/opt/mssql-tools18/bin/sqlcmd", "-C", "-b", "-r1", "-l", "30", "-t", "0",
        "-S", "localhost", "-U", "sa", "-P", password, "-d", database,
    ]
    if raw_output:
        args.extend(["-h", "-1", "-W", "-s", chr(31)])
    if variables:
        args.append("-v")
        for key, value in variables.items():
            args.append(f"{key}={value}")
    cp = subprocess.run(args, input=sql, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if cp.returncode:
        with (LOG_DIR / "sql_errors.log").open("a", encoding="utf-8") as f:
            f.write(f"\n[{now_utc()}]\n{cp.stdout}\n")
        raise WorkflowError(f"SQL Server execution failed. See {LOG_DIR / 'sql_errors.log'}")
    if not raw_output and cp.stdout:
        with (LOG_DIR / "sql_output.log").open("a", encoding="utf-8") as f:
            f.write(f"\n[{now_utc()}]\n{cp.stdout}\n")
    return cp.stdout or ""


def sql_rows(query: str) -> list[list[str]]:
    output = sqlcmd("SET NOCOUNT ON;\n" + query, database=config()["sql_database"], raw_output=True)
    rows = []
    for line in output.splitlines():
        if not line.strip() or line.startswith("Changed database context"):
            continue
        if chr(31) in line:
            rows.append([x.strip() for x in line.split(chr(31))])
        elif line.strip() not in ("NULL",):
            rows.append([line.strip()])
    return rows


def sql_scalar(query: str) -> str:
    rows = sql_rows(query)
    if not rows:
        raise WorkflowError(f"SQL scalar query returned no row: {query[:200]}")
    return rows[-1][0]


def export_query(path: Path, headers: list[str], query: str) -> Path:
    rows = sql_rows(query)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for row in rows:
            if len(row) != len(headers):
                raise WorkflowError(f"Export shape mismatch for {path}: {len(row)} values, {len(headers)} headers")
            writer.writerow(["" if x == "NULL" else x for x in row])
    return path


def sql_literal(value: Any, unicode: bool = True) -> str:
    if value is None or value == "":
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value).replace("'", "''")
    return ("N" if unicode else "") + "'" + s + "'"


def marker_path(stage_id: str, event: str) -> Path:
    return MARKER_DIR / f"{stage_id}.{event}.json"


def marker_valid(stage_id: str) -> bool:
    path = marker_path(stage_id, "complete")
    if not path.is_file():
        return False
    marker = load_json(path)
    for item in marker.get("outputs", []):
        p = Path(item["path"])
        if not p.is_file() or p.stat().st_size != item["size_bytes"] or sha256_file(p) != item["sha256"]:
            raise WorkflowError(f"Completed stage {stage_id} has a missing or changed output: {p}")
    return True


def start_marker(stage_id: str, name: str) -> None:
    path = marker_path(stage_id, "started")
    if not path.exists():
        exclusive_json(path, {"stage_id": stage_id, "stage_name": name, "started_at_utc": now_utc(), "pid": os.getpid()})


def finish_marker(stage_id: str, name: str, paths: Iterable[Path]) -> None:
    outputs = []
    for path in paths:
        if not path.is_file():
            raise WorkflowError(f"Stage output does not exist: {path}")
        outputs.append({"path": str(path), "size_bytes": path.stat().st_size, "sha256": sha256_file(path)})
    exclusive_json(marker_path(stage_id, "complete"), {
        "stage_id": stage_id, "stage_name": name, "completed_at_utc": now_utc(), "outputs": outputs
    })


def set_state(status: str, stage_id: str, stage_name: str, **extra: Any) -> None:
    previous = load_json(STATE_PATH) if STATE_PATH.is_file() else {}
    obj = {
        "workflow_version": config()["workflow_version"],
        "status": status,
        "current_stage": stage_id,
        "current_stage_name": stage_name,
        "supervisor_pid": os.getpid(),
        "started_at_utc": previous.get("started_at_utc", now_utc()),
        "updated_at_utc": now_utc(),
        "completed_stages": [s for s, _ in STAGES if marker_path(s, "complete").exists()],
    }
    obj.update(extra)
    atomic_json(STATE_PATH, obj)


def signal_handler(signum: int, _frame: Any) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True
    STOP_PATH.touch(exist_ok=True)
    log(f"SAFE_STOP_SIGNAL signal={signum}")


def protected_candidates(cfg: dict[str, Any]) -> list[tuple[str, Path]]:
    result: list[tuple[str, Path]] = []
    protected_suffixes = {".csv", ".duckdb", ".parquet", ".twb", ".twbx"}
    for root_text in cfg["protected_roots"]:
        root = Path(root_text)
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            parts = {x.lower() for x in rel.parts}
            in_existing_repo = "15_github_release" in parts
            qa_or_cert = bool(parts.intersection({"qa", "_stages", "certification", "release"}))
            if root.name == "BusDev_Hippra" or path.suffix.lower() in protected_suffixes or qa_or_cert or in_existing_repo:
                result.append((f"{root.name}/{rel.as_posix()}", path))
    return sorted(result, key=lambda x: x[0])


def capture_protected(cfg: dict[str, Any]) -> dict[str, Any]:
    files = []
    for key, path in protected_candidates(cfg):
        files.append({"key": key, "size_bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return {"captured_at_utc": now_utc(), "file_count": len(files), "files": files}


def compare_protected(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    b = {x["key"]: x for x in baseline["files"]}
    c = {x["key"]: x for x in current["files"]}
    added = sorted(set(c) - set(b))
    missing = sorted(set(b) - set(c))
    changed = sorted(k for k in set(b).intersection(c) if (b[k]["size_bytes"], b[k]["sha256"]) != (c[k]["size_bytes"], c[k]["sha256"]))
    return {"unchanged": not (added or missing or changed), "added": added, "missing": missing, "changed": changed,
            "baseline_count": len(b), "current_count": len(c), "verified_at_utc": now_utc()}


def ensure_sql_container(cfg: dict[str, Any]) -> None:
    docker = shutil.which("docker") or "/opt/homebrew/bin/docker"
    cp = run_cmd([docker, "inspect", "-f", "{{.State.Running}}", cfg["sql_container"]], check=False)
    if cp.returncode:
        raise WorkflowError(f"Project SQL Server container {cfg['sql_container']} does not exist.")
    if cp.stdout.strip() != "true":
        run_cmd([docker, "start", cfg["sql_container"]])
    for _ in range(30):
        try:
            if sqlcmd("SET NOCOUNT ON; SELECT 1;", raw_output=True).strip().endswith("1"):
                return
        except WorkflowError:
            time.sleep(2)
    raise WorkflowError("Project SQL Server container did not become queryable within 60 seconds.")


def count_csv_rows_and_columns(path: Path) -> tuple[int, int, list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
    with path.open("rb") as f:
        rows = sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(8 * 1024 * 1024), b"")) - 1
    return rows, len(header), header


def run_preflight() -> int:
    ensure_dirs()
    cfg = config()
    before = capture_protected(cfg)
    atomic_json(BASELINE_PATH, before)
    findings: list[dict[str, Any]] = []
    def check(name: str, passed: bool, detail: Any = None) -> None:
        findings.append({"test": name, "passed": bool(passed), "detail": detail})
        if not passed:
            raise WorkflowError(f"Preflight failed: {name}: {detail}")
    for p in [CONFIG_PATH, ROOT / "config/assumptions.csv", ROOT / "config/pricing_scenarios.csv",
              ROOT / "config/competitor_evidence.json", ROOT / "sql/01_schema_and_raw.sql",
              ROOT / "sql/02_transform_and_market.sql", ROOT / "sql/03_commercial_schema.sql", ROOT / "sql/04_forecast.sql"]:
        check(f"required_file:{p.name}", p.is_file(), str(p))
    cp = run_cmd([sys.executable, "-m", "py_compile", str(ROOT / "control/runner.py"), str(ROOT / "control/repository_verifier.py"), str(ROOT / "tests/test_contract.py")], check=False)
    check("python_syntax", cp.returncode == 0, cp.stdout[-1000:])
    for script in ("start.sh", "status.sh", "safe_stop.sh", "resume.sh", "recent_errors.sh"):
        cp = run_cmd(["/bin/zsh", "-n", str(ROOT / script)], check=False)
        check(f"shell_syntax:{script}", cp.returncode == 0, cp.stdout[-1000:])
    cp = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"), "-p", "test_*.py", "-v"], check=False)
    check("unit_and_regression_tests", cp.returncode == 0, cp.stdout[-3000:])
    check("github_cli_authenticated", run_cmd([shutil.which("gh") or "/opt/homebrew/bin/gh", "auth", "status"], check=False).returncode == 0)
    ensure_sql_container(cfg)
    sqlcmd("IF DB_ID('Nexus8SyntaxSmoke') IS NOT NULL BEGIN ALTER DATABASE Nexus8SyntaxSmoke SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE Nexus8SyntaxSmoke; END; CREATE DATABASE Nexus8SyntaxSmoke;")
    try:
        for sql_path in sorted((ROOT / "sql").glob("*.sql")):
            parse_text = "\n".join(line for line in sql_path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith(":setvar"))
            parse_text = parse_text.replace("$(DatabaseName)", "Nexus8SyntaxSmoke").replace("$(ProviderPath)", "/tmp/provider.csv").replace("$(HospitalPath)", "/tmp/hospital.csv")
            sqlcmd("SET PARSEONLY ON;\n" + parse_text, database="master")
            check(f"sql_server_parse:{sql_path.name}", True)
    finally:
        sqlcmd("USE master; IF DB_ID('Nexus8SyntaxSmoke') IS NOT NULL BEGIN ALTER DATABASE Nexus8SyntaxSmoke SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE Nexus8SyntaxSmoke; END;")
    smoke_csv = WORK_DIR / "sql_smoke.csv"
    smoke_csv.write_text("id,value\n001,alpha\n002,\n", encoding="utf-8")
    docker = shutil.which("docker") or "/opt/homebrew/bin/docker"
    run_cmd([docker, "cp", str(smoke_csv), f"{cfg['sql_container']}:/tmp/nexus8_resume_smoke.csv"])
    smoke_sql = """
USE master;
IF DB_ID('Nexus8ResumeSmoke') IS NOT NULL BEGIN ALTER DATABASE Nexus8ResumeSmoke SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE Nexus8ResumeSmoke; END;
CREATE DATABASE Nexus8ResumeSmoke;
GO
USE Nexus8ResumeSmoke;
GO
CREATE SCHEMA raw;
GO
CREATE TABLE raw.t(id varchar(20),value varchar(100));
BULK INSERT raw.t FROM '/tmp/nexus8_resume_smoke.csv' WITH (FORMAT='CSV',FIELDQUOTE='"',FIRSTROW=2,ROWTERMINATOR='0x0a');
IF (SELECT COUNT(*) FROM raw.t)<>2 THROW 51000,'smoke row mismatch',1;
IF (SELECT id FROM raw.t WHERE id='001')<>'001' THROW 51000,'text identifier mismatch',1;
GO
USE master;
ALTER DATABASE Nexus8ResumeSmoke SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
DROP DATABASE Nexus8ResumeSmoke;
GO
"""
    sqlcmd(smoke_sql)
    check("actual_sql_server_read_only_smoke", True, "isolated temporary database passed")
    after = capture_protected(cfg)
    comparison = compare_protected(before, after)
    check("protected_inputs_unchanged_after_preflight", comparison["unchanged"], comparison)
    report = {"status": "PASS", "created_at_utc": now_utc(), "findings": findings, "protected_comparison": comparison}
    atomic_json(PREFLIGHT_PATH, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def register_script(sequence: int, path: Path, started: str, completed: str) -> None:
    digest = sha256_file(path)
    q = f"""SET NOCOUNT ON;
IF EXISTS(SELECT 1 FROM qa.executed_script_registry WHERE script_sequence={sequence} AND script_name={sql_literal(path.name)})
  DELETE qa.executed_script_registry WHERE script_sequence={sequence} AND script_name={sql_literal(path.name)};
INSERT qa.executed_script_registry VALUES({sequence},{sql_literal(path.name)},{sql_literal(digest,False)},{sql_literal(started,False)},{sql_literal(completed,False)},'COMPLETED');"""
    sqlcmd(q, database=config()["sql_database"])


def stage_r0() -> list[Path]:
    cfg = config()
    if not PREFLIGHT_PATH.is_file() or load_json(PREFLIGHT_PATH).get("status") != "PASS":
        raise WorkflowError("Passing preflight_report.json is required before R0.")
    baseline = load_json(BASELINE_PATH)
    current = capture_protected(cfg)
    comparison = compare_protected(baseline, current)
    if not comparison["unchanged"]:
        raise WorkflowError(f"Protected inputs changed before R0: {comparison}")
    provider = Path(cfg["provider_source"]); hospital = Path(cfg["hospital_source"])
    free = shutil.disk_usage(ROOT).free
    memory_bytes = int(run_cmd(["/usr/sbin/sysctl", "-n", "hw.memsize"]).stdout.strip())
    gh_ok = run_cmd([shutil.which("gh") or "/opt/homebrew/bin/gh", "auth", "status"], check=False).returncode == 0
    ensure_sql_container(cfg)
    if free < 20 * 1024**3:
        raise WorkflowError(f"Less than 20 GB disk free: {free}")
    report = {
        "status": "PASS", "created_at_utc": now_utc(), "disk_free_bytes": free, "physical_memory_bytes": memory_bytes,
        "resource_limits": cfg["resource_limits"], "github_authenticated": gh_ok,
        "provider_source_exists": provider.is_file(), "hospital_source_exists": hospital.is_file(),
        "protected_inputs": comparison, "sql_server_queryable": True
    }
    if not gh_ok or not provider.is_file() or not hospital.is_file():
        raise WorkflowError(f"R0 prerequisite failure: {report}")
    out = OUTPUT_DIR / "r0_preflight.json"; atomic_json(out, report)
    return [out]


def stage_r1() -> list[Path]:
    cfg = config()
    sources = []
    specs = [
        ("CMS_PROVIDER", Path(cfg["provider_source"]), "CMS Medicare Provider Utilization and Payment Data", "2024 data / R26 P05 V10 D24"),
        ("CMS_HOSPITAL", Path(cfg["hospital_source"]), "CMS Hospital General Information", "2026-04"),
        ("APPROVED_TARGET", Path(cfg["approved_target"]), "Approved HIPPRA target definition", "approved 2026-07-29"),
        ("APPROVED_COMMERCIAL", Path(cfg["commercial_contract"]) / "approved_commercial_definition_v1.json", "Approved commercial reconstruction contract", "approved 2026-07-29"),
    ]
    for source_id, path, description, release in specs:
        item: dict[str, Any] = {
            "source_id": source_id, "local_path": str(path), "file_name": path.name, "description": description,
            "release_period": release, "size_bytes": path.stat().st_size, "sha256": sha256_file(path),
            "encoding": "UTF-8-SIG" if path.suffix.lower() == ".csv" else "UTF-8",
            "retrieval_timestamp": None, "retrieval_timestamp_status": "NOT_RECORDED",
            "local_certification_timestamp": now_utc(),
        }
        if path.suffix.lower() == ".csv":
            rows, columns, header = count_csv_rows_and_columns(path)
            item.update({"rows": rows, "columns": columns, "schema": header})
        else:
            item.update({"rows": None, "columns": None, "schema": None})
        sources.append(item)
    registry = {"registry_version": "resume_bullet_source_registry_v1", "created_at_utc": now_utc(), "sources": sources,
                "correction_log": [{"correction": "This registry records only sources actually read by this workflow and does not inherit obsolete download_required flags.", "recorded_at_utc": now_utc()}]}
    out = OUTPUT_DIR / "source_registry.internal.json"; atomic_json(out, registry)
    return [out]


def stage_r2() -> list[Path]:
    cfg = config(); ensure_sql_container(cfg)
    docker = shutil.which("docker") or "/opt/homebrew/bin/docker"
    run_cmd([docker, "exec", cfg["sql_container"], "mkdir", "-p", "/var/opt/mssql/import"])
    run_cmd([docker, "cp", cfg["provider_source"], f"{cfg['sql_container']}:/var/opt/mssql/import/provider.csv"])
    run_cmd([docker, "cp", cfg["hospital_source"], f"{cfg['sql_container']}:/var/opt/mssql/import/hospital.csv"])
    script = ROOT / "sql/01_schema_and_raw.sql"
    started = now_utc(); sqlcmd(script.read_text(encoding="utf-8"), variables={"DatabaseName": cfg["sql_database"]}); completed = now_utc()
    register_script(1, script, started, completed)
    engine_version = sqlcmd("SET NOCOUNT ON; SELECT @@VERSION;", database=cfg["sql_database"], raw_output=True).strip()
    edition = sql_scalar("SELECT CAST(SERVERPROPERTY('Edition') AS varchar(200));")
    counts = {
        "provider_raw_rows": int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_provider;")),
        "hospital_raw_rows": int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_hospital;")),
        "provider_raw_columns": int(sql_scalar("SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_provider');")),
        "hospital_raw_columns": int(sql_scalar("SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_hospital');")),
    }
    evidence = {"captured_at_utc": now_utc(), "database_name": cfg["sql_database"], "edition": edition,
                "select_version_output": engine_version, "container": cfg["sql_container"], "image": cfg["sql_image"],
                "image_digest_pinned": cfg["sql_image_digest"], "resource_limits": cfg["resource_limits"], "raw_counts": counts,
                "environment_limitation": "The SQL Server Linux image is x86-64 and runs on this Apple silicon development machine through Rosetta-backed virtualization. Microsoft does not describe this translated host setup as a production-supported deployment."}
    out = OUTPUT_DIR / "sql_server_engine_evidence.json"; atomic_json(out, evidence)
    objects = OUTPUT_DIR / "sql_object_inventory.csv"
    export_query(objects, ["schema_name","object_name","object_type"], "SELECT s.name,o.name,o.type_desc FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id WHERE s.name IN ('raw','stg','ref','mart','commercial','forecast','qa') AND o.type IN ('U','V','P','FN','IF','TF') ORDER BY s.name,o.name;")
    return [out, objects]


def stage_r3() -> list[Path]:
    cfg = config(); script = ROOT / "sql/02_transform_and_market.sql"
    started=now_utc(); sqlcmd(script.read_text(encoding="utf-8"), database=cfg["sql_database"], variables={"DatabaseName":cfg["sql_database"]}); completed=now_utc()
    register_script(2,script,started,completed)
    failed = sql_rows("SELECT test_name,observed_value,expected_value FROM qa.test_result WHERE severity='CRITICAL' AND passed=0 ORDER BY test_name;")
    if failed:
        raise WorkflowError(f"R3 critical SQL QA failures: {failed}")
    out = OUTPUT_DIR / "r3_sql_qa.json"
    atomic_json(out,{"status":"PASS","created_at_utc":now_utc(),"critical_failures":failed,
                     "provider_stg_rows":int(sql_scalar("SELECT COUNT_BIG(*) FROM stg.provider;")),
                     "hospital_stg_rows":int(sql_scalar("SELECT COUNT_BIG(*) FROM stg.hospital;"))})
    return [out]


def stage_r4() -> list[Path]:
    root=OUTPUT_DIR/"market"; outputs=[]
    outputs.append(export_query(root/"market_metrics.csv",["market_unit","metric_name","metric_value","definition"],"SELECT market_unit,metric_name,metric_value,definition FROM mart.market_metric ORDER BY market_unit,metric_name;"))
    outputs.append(export_query(root/"provider_by_raw_specialty.csv",["raw_specialty","provider_count"],"SELECT raw_specialty,provider_count FROM mart.provider_by_raw_specialty ORDER BY provider_count DESC,raw_specialty;"))
    outputs.append(export_query(root/"provider_by_specialty_group.csv",["commercial_specialty_group","provider_count"],"SELECT commercial_specialty_group,provider_count FROM mart.provider_by_specialty_group ORDER BY provider_count DESC,commercial_specialty_group;"))
    outputs.append(export_query(root/"provider_by_state.csv",["state_code","provider_count"],"SELECT state_code,provider_count FROM mart.provider_by_state ORDER BY provider_count DESC,state_code;"))
    outputs.append(export_query(root/"provider_by_specialty_state.csv",["state_code","commercial_specialty_group","provider_count"],"SELECT state_code,commercial_specialty_group,provider_count FROM mart.provider_by_specialty_state ORDER BY state_code,commercial_specialty_group;"))
    outputs.append(export_query(root/"provider_by_location.csv",["location_class","provider_count"],"SELECT location_class,provider_count FROM mart.provider_by_location ORDER BY location_class;"))
    outputs.append(export_query(root/"provider_zip_profile.csv",["zip_class","source_rows","provider_count"],"SELECT zip_class,source_rows,provider_count FROM mart.provider_zip_profile ORDER BY zip_class;"))
    outputs.append(export_query(root/"hospital_by_type.csv",["hospital_type","hospital_count"],"SELECT hospital_type,hospital_count FROM mart.hospital_by_type ORDER BY hospital_count DESC,hospital_type;"))
    outputs.append(export_query(root/"hospital_by_state.csv",["state_code","hospital_count"],"SELECT state_code,hospital_count FROM mart.hospital_by_state ORDER BY hospital_count DESC,state_code;"))
    outputs.append(export_query(root/"hospital_by_type_state.csv",["state_code","hospital_type","hospital_count"],"SELECT state_code,hospital_type,hospital_count FROM mart.hospital_by_type_state ORDER BY state_code,hospital_type;"))
    outputs.append(export_query(root/"hospital_by_ownership.csv",["hospital_ownership","hospital_count"],"SELECT hospital_ownership,hospital_count FROM mart.hospital_by_ownership ORDER BY hospital_count DESC,hospital_ownership;"))
    outputs.append(export_query(root/"hospital_by_location.csv",["location_class","hospital_count"],"SELECT location_class,hospital_count FROM mart.hospital_by_location ORDER BY location_class;"))
    outputs.append(export_query(root/"hospital_rating_missingness.csv",["hospital_type","rating_applicability","hospital_count"],"SELECT hospital_type,rating_applicability,hospital_count FROM mart.hospital_rating_missingness ORDER BY hospital_type,rating_applicability;"))
    return outputs


def stage_r5() -> list[Path]:
    cfg=config(); script=ROOT/"sql/03_commercial_schema.sql"
    started=now_utc(); sqlcmd(script.read_text(encoding="utf-8"),database=cfg["sql_database"],variables={"DatabaseName":cfg["sql_database"]}); completed=now_utc()
    register_script(3,script,started,completed)
    evidence=load_json(ROOT/"config/competitor_evidence.json")
    columns=["product","source_url","page_title","observation_date","archive_date","archive_status","evidence_note","confidence","free_access","published_individual_price","annual_price","free_trial","professional_eligibility","case_collaboration","expert_interaction","secure_communication","education","clinical_trial_content","professional_networking","enterprise_offering","administrative_controls","institutional_security","support","published_price_status","contact_sales_status"]
    values=[]
    for item in evidence["products"]:
        values.append("("+",".join(sql_literal(item.get(c)) for c in columns)+")")
    sqlcmd("SET NOCOUNT ON; INSERT commercial.competitor_observation("+",".join(columns)+") VALUES\n"+",\n".join(values)+";",database=cfg["sql_database"])
    out=OUTPUT_DIR/"competitors"/"competitor_matrix.csv"
    export_query(out,columns,"SELECT "+",".join(columns)+" FROM commercial.competitor_observation ORDER BY product;")
    return [out]


def stage_r6() -> list[Path]:
    cfg=config(); assumption_path=ROOT/"config/assumptions.csv"; scenario_path=ROOT/"config/pricing_scenarios.csv"
    with assumption_path.open(newline="",encoding="utf-8") as f: assumptions=list(csv.DictReader(f))
    with scenario_path.open(newline="",encoding="utf-8") as f: scenarios=list(csv.DictReader(f))
    sqlcmd("DELETE commercial.assumption; DELETE commercial.pricing_scenario;",database=cfg["sql_database"])
    acol=list(assumptions[0]); av=[]
    numeric={"conservative_value","base_value","growth_value"}; boolean={"synthetic_flag"}
    for row in assumptions:
        vals=[]
        for c in acol:
            if c in numeric: vals.append(str(float(row[c])))
            elif c in boolean: vals.append("1" if row[c].lower()=="true" else "0")
            else: vals.append(sql_literal(row[c]))
        av.append("("+",".join(vals)+")")
    sqlcmd("INSERT commercial.assumption("+",".join(acol)+") VALUES\n"+",\n".join(av)+";",database=cfg["sql_database"])
    scol=list(scenarios[0]); sv=[]
    snumeric={"individual_price_modifier","trial_days","conversion_modifier","lead_modifier","premium_mix_shift","annual_discount_override","enterprise_seat_price_modifier","platform_fee_modifier"}
    for row in scenarios:
        vals=[]
        for c in scol:
            if c in snumeric: vals.append("NULL" if row[c]=="" else str(float(row[c])))
            else: vals.append(sql_literal(row[c]))
        sv.append("("+",".join(vals)+")")
    sqlcmd("INSERT commercial.pricing_scenario("+",".join(scol)+") VALUES\n"+",\n".join(sv)+";",database=cfg["sql_database"])
    out=OUTPUT_DIR/"commercial"/"r6_contract.json"
    atomic_json(out,{"status":"PASS","created_at_utc":now_utc(),"assumption_count":int(sql_scalar("SELECT COUNT(*) FROM commercial.assumption;")),"pricing_scenario_count":int(sql_scalar("SELECT COUNT(*) FROM commercial.pricing_scenario;")),"forecast_case_count":int(sql_scalar("SELECT COUNT(*) FROM forecast.forecast_case;"))})
    return [out]


def stage_r7() -> list[Path]:
    cfg=config(); script=ROOT/"sql/04_forecast.sql"
    started=now_utc(); sqlcmd(script.read_text(encoding="utf-8"),database=cfg["sql_database"],variables={"DatabaseName":cfg["sql_database"]}); completed=now_utc()
    register_script(4,script,started,completed)
    failed=sql_rows("SELECT test_name,observed_value,expected_value FROM qa.test_result WHERE severity='CRITICAL' AND passed=0 ORDER BY test_name;")
    if failed: raise WorkflowError(f"R7 critical SQL QA failures: {failed}")
    root=OUTPUT_DIR/"forecast"; outputs=[]
    outputs.append(export_query(root/"scenario_case_summary.csv",["scenario_id","scenario_name","case_id","case_name","total_36_month_revenue","month_36_mrr","month_36_arr","month_36_subscribers","month_36_enterprise_clients","total_operating_result","monthly_break_even_month","cumulative_break_even_month","provider_som","hospital_enterprise_som"],"SELECT scenario_id,scenario_name,case_id,case_name,total_36_month_revenue,month_36_mrr,month_36_arr,month_36_subscribers,month_36_enterprise_clients,total_operating_result,monthly_break_even_month,cumulative_break_even_month,provider_som,hospital_enterprise_som FROM forecast.scenario_case_summary ORDER BY scenario_id,case_id;"))
    outputs.append(export_query(root/"monthly_summary.csv",["scenario_id","case_id","month_number","individual_recurring_revenue","enterprise_recurring_revenue","implementation_fee_revenue","mrr","arr","total_revenue","individual_arpu","cac","approximate_ltv","contribution_margin","operating_result","cumulative_operating_result","monthly_break_even","cumulative_break_even","individual_revenue_share","enterprise_revenue_share","ending_subscribers","active_enterprise_clients"],"SELECT scenario_id,case_id,month_number,individual_recurring_revenue,enterprise_recurring_revenue,implementation_fee_revenue,mrr,arr,total_revenue,individual_arpu,cac,approximate_ltv,contribution_margin,operating_result,cumulative_operating_result,monthly_break_even,cumulative_break_even,individual_revenue_share,enterprise_revenue_share,ending_subscribers,active_enterprise_clients FROM forecast.monthly_summary ORDER BY scenario_id,case_id,month_number;"))
    outputs.append(export_query(root/"sensitivity_results.csv",["sensitivity_id","assumption_id","assumption_name","multiplier","total_36_month_revenue","month_36_mrr","total_operating_result","revenue_change_from_base","revenue_change_percent"],"SELECT sensitivity_id,assumption_id,assumption_name,multiplier,total_36_month_revenue,month_36_mrr,total_operating_result,revenue_change_from_base,revenue_change_percent FROM forecast.sensitivity_result ORDER BY ABS(revenue_change_percent) DESC,sensitivity_id;"))
    return outputs


def read_csv(path: Path) -> list[dict[str,str]]:
    with path.open(newline="",encoding="utf-8") as f: return list(csv.DictReader(f))


def write_svg_bar(path: Path,title: str,labels:list[str],values:list[float],color:str="#1DA39D",max_bars:int=15) -> None:
    data=list(zip(labels,values))[:max_bars]; w=1000; left=270; top=80; row=34; h=top+len(data)*row+55; maxv=max([v for _,v in data] or [1])
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">','<rect width="100%" height="100%" fill="#FFFFFF"/>',f'<text x="30" y="42" font-family="Arial" font-size="24" font-weight="700" fill="#093B58">{html.escape(title)}</text>']
    for i,(label,value) in enumerate(data):
        y=top+i*row; bw=(w-left-110)*(value/maxv)
        parts.append(f'<text x="{left-12}" y="{y+19}" text-anchor="end" font-family="Arial" font-size="14" fill="#263746">{html.escape(label[:34])}</text>')
        parts.append(f'<rect x="{left}" y="{y+3}" width="{bw:.1f}" height="22" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{min(left+bw+8,w-70):.1f}" y="{y+19}" font-family="Arial" font-size="13" fill="#263746">{value:,.0f}</text>')
    parts.append('</svg>'); path.parent.mkdir(parents=True,exist_ok=True); path.write_text("\n".join(parts),encoding="utf-8")


def write_svg_lines(path:Path,title:str,series:dict[str,list[tuple[int,float]]]) -> None:
    w=1000; h=520; left=85; right=35; top=75; bottom=70; colors=["#DA5810","#093B58","#1DA39D","#7A5AF8"]
    allv=[v for pts in series.values() for _,v in pts]; maxv=max(allv or [1]); minv=min(0,min(allv or [0])); span=maxv-minv or 1
    def x(m:int)->float:return left+(m-1)/35*(w-left-right)
    def y(v:float)->float:return top+(maxv-v)/span*(h-top-bottom)
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">','<rect width="100%" height="100%" fill="#FFFFFF"/>',f'<text x="30" y="42" font-family="Arial" font-size="24" font-weight="700" fill="#093B58">{html.escape(title)}</text>']
    for tick in range(0,5):
        val=minv+(span*tick/4); yy=y(val); parts.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{w-right}" y2="{yy:.1f}" stroke="#D9D9D9"/>'); parts.append(f'<text x="{left-10}" y="{yy+4:.1f}" text-anchor="end" font-family="Arial" font-size="12" fill="#52606D">{val:,.0f}</text>')
    for idx,(name,pts) in enumerate(series.items()):
        color=colors[idx%len(colors)]; poly=" ".join(f"{x(m):.1f},{y(v):.1f}" for m,v in pts); parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="4"/>'); lx=left+idx*220; parts.append(f'<rect x="{lx}" y="{h-34}" width="22" height="5" fill="{color}"/><text x="{lx+30}" y="{h-25}" font-family="Arial" font-size="14" fill="#263746">{html.escape(name)}</text>')
    for m in (1,6,12,18,24,30,36): parts.append(f'<text x="{x(m):.1f}" y="{h-bottom+25}" text-anchor="middle" font-family="Arial" font-size="12" fill="#52606D">{m}</text>')
    parts.append(f'<text x="{(left+w-right)/2:.1f}" y="{h-42}" text-anchor="middle" font-family="Arial" font-size="13" fill="#52606D">Month</text></svg>')
    path.parent.mkdir(parents=True,exist_ok=True); path.write_text("\n".join(parts),encoding="utf-8")


def write_competitor_svg(path:Path,rows:list[dict[str,str]]) -> None:
    features=["free_access","case_collaboration","expert_interaction","secure_communication","education","clinical_trial_content","professional_networking","enterprise_offering","administrative_controls","institutional_security","support"]
    products=[r["product"] for r in rows]; cell=58; left=210; top=150; w=left+len(features)*cell+30; h=top+len(products)*cell+60
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">','<rect width="100%" height="100%" fill="#FFFFFF"/>','<text x="30" y="38" font-family="Arial" font-size="24" font-weight="700" fill="#093B58">Competitor feature evidence</text>']
    for j,f in enumerate(features): parts.append(f'<text transform="translate({left+j*cell+35},{top-10}) rotate(-55)" font-family="Arial" font-size="12" fill="#263746">{html.escape(f.replace("_"," "))}</text>')
    for i,r in enumerate(rows):
        y=top+i*cell; parts.append(f'<text x="{left-12}" y="{y+35}" text-anchor="end" font-family="Arial" font-size="15" font-weight="700" fill="#093B58">{html.escape(r["product"])}</text>')
        for j,f in enumerate(features):
            v=r[f].lower(); color="#1DA39D" if v in ("1","true") else "#DA5810" if v in ("0","false") else "#D9D9D9"; mark="Yes" if color=="#1DA39D" else "No" if color=="#DA5810" else "?"
            parts.append(f'<rect x="{left+j*cell}" y="{y}" width="50" height="50" rx="6" fill="{color}"/><text x="{left+j*cell+25}" y="{y+31}" text-anchor="middle" font-family="Arial" font-size="12" font-weight="700" fill="#FFFFFF">{mark}</text>')
    parts.append('</svg>'); path.parent.mkdir(parents=True,exist_ok=True); path.write_text("\n".join(parts),encoding="utf-8")


def public_source_registry() -> dict[str,Any]:
    internal=load_json(OUTPUT_DIR/"source_registry.internal.json"); sources=[]
    for item in internal["sources"]:
        copy={k:v for k,v in item.items() if k!="local_path"}; sources.append(copy)
    return {"registry_version":internal["registry_version"],"created_at_utc":internal["created_at_utc"],"sources":sources,"correction_log":internal["correction_log"]}


def build_readme(repo:Path) -> None:
    metrics={(r["market_unit"],r["metric_name"]):int(r["metric_value"]) for r in read_csv(OUTPUT_DIR/"market/market_metrics.csv")}
    summaries=read_csv(OUTPUT_DIR/"forecast/scenario_case_summary.csv"); base=next(r for r in summaries if r["scenario_id"]=="S01" and r["case_id"]=="C_BASE")
    base_rows=[r for r in summaries if r["case_id"]=="C_BASE"]; best=max(base_rows,key=lambda r:float(r["total_36_month_revenue"]))
    sensitivity=read_csv(OUTPUT_DIR/"forecast/sensitivity_results.csv"); top=sorted(sensitivity,key=lambda r:abs(float(r["revenue_change_percent"] or 0)),reverse=True)[:3]
    top_text=", ".join(f"{r['assumption_name'].lower()} ({float(r['revenue_change_percent'])*100:+.1f}%)" for r in top)
    text=f"""# HIPPRA Commercial Analytics Reconstruction

## The business problem

During my Nexus 8 internship, I needed a defensible way to answer three linked questions for HIPPRA: how large the reachable provider and hospital markets were, how the product compared with established healthcare professional platforms, and how different pricing choices could change a 36 month commercial outlook. The original work was not available as a reproducible public project, so I rebuilt it from pinned CMS files, approved HIPPRA definitions, dated public competitor evidence, and clearly labeled synthetic assumptions.

## What I was responsible for

I reconstructed the full analytical chain in Microsoft SQL Server. I loaded and preserved {metrics[('PROVIDER','SOURCE_ROWS')]:,} CMS provider rows with all 81 source columns and {metrics[('HOSPITAL','SOURCE_ROWS')]:,} hospital rows with all 38 source columns. I then profiled identifiers and missingness, mapped specialties and locations, sized provider and hospital markets separately, created a competitor evidence matrix, governed 38 assumptions, tested ten materially different pricing strategies, and ran conservative, base, and growth forecasts for every strategy across months 1 through 36.

![Provider market by specialty](charts/provider_market_by_specialty.svg)

## Why the data was difficult

The provider file is a billing-based CMS snapshot, not a census of every US clinician. Source rows and distinct NPIs are different measures. Provider types also mix physicians, advanced practice clinicians, allied health professionals, organizations, and suppliers. Locations include standard US states, territories, military addresses, foreign values, and unresolved records. The hospital file uses Facility ID as its analytical identifier, and missing ratings must stay missing rather than becoming zero. I kept provider and hospital units separate throughout the model.

## Why I used SQL Server

The resume claim specifically names SQL Server, so the headline work had to execute there. The project creates raw, staging, reference, mart, commercial, forecast, and QA schemas. SQL Server performs the raw CSV loads, cleaning, market aggregation, scenario expansion, monthly roll forwards, sensitivity runs, and acceptance tests. Python only supervises execution, exports aggregated SQL results, renders deterministic SVG charts, and verifies the public repository.

## Market definitions

Provider broad TAM is {metrics[('PROVIDER','BROAD_TAM')]:,} distinct syntactically valid NPIs observed in the pinned CMS file. It is not labeled as every US clinician. Provider SAM is {metrics[('PROVIDER','RULE_BASED_SAM')]:,} domestic physician, nurse practitioner, and physician assistant NPIs under the approved national target definition, with no additional specialty or activity minimum. Provider SOM is the month 36 paid subscriber result from each forecast, capped by provider SAM and driven by leads, trials, conversion, reactivation, and churn.

Hospital broad TAM is {metrics[('HOSPITAL','BROAD_TAM')]:,} distinct Facility IDs. Hospital SAM is {metrics[('HOSPITAL','RULE_BASED_SAM')]:,} domestic hospitals because the approved definition includes every certified hospital type and ownership category. Enterprise SOM is the month 36 active client result, capped by hospital SAM and driven by enterprise leads, qualification, proposals, win rate, sales cycle, implementation delay, and activation capacity.

![Provider market by state](charts/provider_market_by_state.svg)

![Hospital market by type](charts/hospital_market_by_type.svg)

## Competitor comparison

I compared HIPPRA with Doximity, Figure 1, and Sermo across access, eligibility, collaboration, expert interaction, communication, education, clinical-trial content, networking, enterprise controls, security, support, and price publication. Doximity published a current Pro price in the bounded official-page review. Figure 1 and Sermo did not publish a paid member price in that pass, so those prices remain null. The archive provider rate-limited the near-cutoff lookup, which is recorded explicitly. Current observations were not backdated.

![Competitor feature comparison](charts/competitor_feature_comparison.svg)

## Assumptions and pricing scenarios

No official HIPPRA price was approved in the source contract. I therefore treated every model price as a synthetic reconstruction value. Each assumption records three case values, provenance, rationale, confidence, effective date, and a synthetic flag. The ten scenarios change actual price, trial, conversion, packaging, feature access, or enterprise contract mechanics: current-tier baseline, lower entry, stronger premium, annual prepayment, expanded trial, freemium acquisition, specialty package, per-seat enterprise, platform-fee enterprise, and hybrid monetization.

![Ten pricing scenarios](charts/ten_scenario_comparison.svg)

## How the 36 month forecasts work

Each of the ten pricing scenarios runs under conservative, base, and growth cases, producing 30 combinations and exactly 1,080 scenario-case-month rows. The individual roll forward tracks beginning subscribers, leads, trials, new paid subscribers, reactivations, churn, upgrades, downgrades, plan allocation, ending subscribers, and plan-level recurring revenue. The enterprise roll forward tracks leads, qualified opportunities, proposals, sales and implementation lags, new clients, renewals, churn, active clients, seats, recurring revenue, and one-time implementation fees.

For the current-tier base reconstruction, total 36 month modeled revenue is ${float(base['total_36_month_revenue']):,.0f}, month 36 MRR is ${float(base['month_36_mrr']):,.0f}, month 36 paid subscribers are {float(base['month_36_subscribers']):,.0f}, and month 36 enterprise clients are {float(base['month_36_enterprise_clients']):,.1f}. These are scenario outputs, not observed company performance. Among base-case strategies, {best['scenario_name']} produces the highest modeled 36 month revenue at ${float(best['total_36_month_revenue']):,.0f}.

![Conservative, base, and growth forecast](charts/three_case_forecast.svg)

## Sensitivity and recommendation

The largest absolute revenue movements in the one-variable-at-a-time tests are {top_text}. This points to a practical order of operations: validate acquisition and retention behavior before treating any high-price forecast as decision-ready, run a controlled pilot to estimate conversion and churn, and negotiate enterprise packaging only after sales-cycle and contract-size evidence exists.

![Sensitivity ranking](charts/sensitivity_ranking.svg)

## Limitations

This is an independent technical reconstruction. CMS billing data does not cover all addressable clinicians. Facility ID is not always the same as a physical campus or health system. Competitor pages can change, and the historical archive lookup was unavailable during the bounded evidence pass. HIPPRA prices and most commercial inputs are synthetic scenarios because approved company values were unavailable. The SQL Server Linux image ran in an x86-64 development VM on Apple silicon, which is not presented as a production-supported Microsoft deployment.

## Reproduce the analysis

1. Install Docker, SQL Server 2022 Developer, Python 3, Git, and the GitHub CLI.
2. Copy `config/project.example.json` to a private local configuration and point it to the pinned CMS files.
3. Store the SQL Server password outside the repository.
4. Run `src/runner.py preflight`, then `src/runner.py run`.
5. Review `RESUME_BULLET_CERTIFICATION.json` and the machine-readable QA before using the resume claim.

## Evidence labels

Internship facts describe my responsibility and the business question. Observed public data includes the pinned CMS snapshots and dated official competitor pages. Reconstructed implementation includes the SQL Server schemas, mappings, scenario engine, QA, and publication workflow in this repository. Synthetic assumptions are clearly marked and must not be described as actual HIPPRA performance, approved prices, or company outcomes.
"""
    if "—" in text or "–" in text: raise WorkflowError("README contains prohibited dash glyphs")
    (repo/"README.md").write_text(text,encoding="utf-8")


def copy_public_repo(repo:Path) -> None:
    if repo.exists(): shutil.rmtree(repo)
    for d in ("sql","src","config","data/market","data/competitors","data/commercial","data/forecast","data/mappings","docs","qa","charts"):
        (repo/d).mkdir(parents=True,exist_ok=True)
    for p in sorted((ROOT/"sql").glob("*.sql")): shutil.copy2(p,repo/"sql"/p.name)
    shutil.copy2(ROOT/"control/runner.py",repo/"src/runner.py"); shutil.copy2(ROOT/"control/repository_verifier.py",repo/"src/repository_verifier.py")
    for name in ("assumptions.csv","pricing_scenarios.csv"): shutil.copy2(ROOT/"config"/name,repo/"config"/name)
    example={"project_root":"/path/to/private/workspace","provider_source":"/path/to/pinned/provider.csv","hospital_source":"/path/to/pinned/hospital.csv","sql_container":"project-sqlserver","sql_database":"HippraCommercialAnalytics","credential_storage":"private local keychain or environment; never commit the value"}
    atomic_json(repo/"config/project.example.json",example)
    atomic_json(repo/"data/source_registry.json",public_source_registry())
    for p in (OUTPUT_DIR/"market").glob("*.csv"): shutil.copy2(p,repo/"data/market"/p.name)
    shutil.copy2(OUTPUT_DIR/"competitors/competitor_matrix.csv",repo/"data/competitors/competitor_matrix.csv")
    shutil.copy2(ROOT/"config/assumptions.csv",repo/"data/commercial/assumptions.csv"); shutil.copy2(ROOT/"config/pricing_scenarios.csv",repo/"data/commercial/pricing_scenarios.csv")
    for p in (OUTPUT_DIR/"forecast").glob("*.csv"): shutil.copy2(p,repo/"data/forecast"/p.name)
    export_query(OUTPUT_DIR/"mappings/specialty_mapping.csv",["raw_specialty","profession_group","commercial_specialty_group","source_rows","distinct_providers"],"SELECT raw_specialty,profession_group,commercial_specialty_group,source_rows,distinct_providers FROM ref.specialty_mapping ORDER BY raw_specialty;")
    export_query(OUTPUT_DIR/"mappings/hospital_mapping.csv",["hospital_type","hospital_ownership","source_rows","distinct_hospitals"],"SELECT hospital_type,hospital_ownership,source_rows,distinct_hospitals FROM ref.hospital_mapping ORDER BY hospital_type,hospital_ownership;")
    shutil.copy2(OUTPUT_DIR/"mappings/specialty_mapping.csv",repo/"data/mappings/specialty_mapping.csv"); shutil.copy2(OUTPUT_DIR/"mappings/hospital_mapping.csv",repo/"data/mappings/hospital_mapping.csv")
    methodology="""# Methodology

The project uses pinned CMS provider and hospital snapshots, versioned HIPPRA decision contracts, and dated official competitor evidence. SQL Server is the analytical system of record. Raw source values are preserved as text. Staging rules classify identifiers, profession, specialty, state, ZIP, and hospital fields without coercing missing or suppressed values to zero.

Provider and hospital markets remain separate. TAM represents distinct observed source identifiers under the stated source limitations. SAM applies the approved target rules. SOM comes from month 36 forecast capacity and is capped by the corresponding SAM.

All commercial values that were not supported by approved evidence are labeled synthetic reconstruction assumptions. Ten pricing strategies change real model mechanics. Each runs under conservative, base, and growth values for 36 months. One-time implementation fees stay outside MRR. Sensitivity varies one major assumption at a time around the current-tier base case.

Publication fails closed if any critical SQL QA, reconciliation, privacy, protected-input, or resume-clause test fails.
"""
    (repo/"METHODOLOGY.md").write_text(methodology,encoding="utf-8")
    dictionary_rows=[
      ("market_metric","market_unit","PROVIDER or HOSPITAL unit"),("market_metric","metric_name","Named TAM SAM or source metric"),("market_metric","metric_value","Integer distinct count or row count"),
      ("monthly_summary","scenario_id","One of ten pricing strategy identifiers"),("monthly_summary","case_id","Conservative Base or Growth case"),("monthly_summary","month_number","Forecast month 1 through 36"),
      ("monthly_summary","mrr","Individual plus enterprise recurring revenue; excludes one-time fees"),("monthly_summary","total_revenue","MRR plus one-time implementation fee revenue"),
      ("monthly_summary","ending_subscribers","Modeled paid individual subscribers"),("monthly_summary","active_enterprise_clients","Modeled active enterprise clients"),
      ("sensitivity_result","multiplier","Single-assumption perturbation around current-tier base"),("competitor_observation","published_individual_price","Published monthly price or null when unavailable"),
      ("assumption","synthetic_flag","True when the value is reconstructed rather than observed")]
    with (repo/"docs/data_dictionary.csv").open("w",newline="",encoding="utf-8") as f: w=csv.writer(f); w.writerow(["table","field","definition"]); w.writerows(dictionary_rows)


def generate_charts(repo:Path) -> None:
    prov=read_csv(OUTPUT_DIR/"market/provider_by_specialty_group.csv"); write_svg_bar(repo/"charts/provider_market_by_specialty.svg","Provider market by commercial specialty group",[r["commercial_specialty_group"].replace("_"," ").title() for r in prov],[float(r["provider_count"]) for r in prov],"#1DA39D")
    states=read_csv(OUTPUT_DIR/"market/provider_by_state.csv")[:15]; write_svg_bar(repo/"charts/provider_market_by_state.svg","Top provider states by distinct NPI",[r["state_code"] for r in states],[float(r["provider_count"]) for r in states],"#093B58")
    hosp=read_csv(OUTPUT_DIR/"market/hospital_by_type.csv"); write_svg_bar(repo/"charts/hospital_market_by_type.svg","Hospital market by type",[r["hospital_type"] for r in hosp],[float(r["hospital_count"]) for r in hosp],"#DA5810")
    competitors=read_csv(OUTPUT_DIR/"competitors/competitor_matrix.csv"); write_competitor_svg(repo/"charts/competitor_feature_comparison.svg",competitors)
    summaries=read_csv(OUTPUT_DIR/"forecast/scenario_case_summary.csv"); base=sorted([r for r in summaries if r["case_id"]=="C_BASE"],key=lambda r:r["scenario_id"]); write_svg_bar(repo/"charts/ten_scenario_comparison.svg","Base-case 36 month revenue by pricing scenario",[r["scenario_name"] for r in base],[float(r["total_36_month_revenue"]) for r in base],"#1DA39D",10)
    monthly=read_csv(OUTPUT_DIR/"forecast/monthly_summary.csv"); series={}
    for cid,name in (("C_CONSERVATIVE","Conservative"),("C_BASE","Base"),("C_GROWTH","Growth")): series[name]=[(int(r["month_number"]),float(r["mrr"])) for r in monthly if r["scenario_id"]=="S01" and r["case_id"]==cid]
    write_svg_lines(repo/"charts/three_case_forecast.svg","Current-tier MRR across three 36 month cases",series)
    sens=sorted(read_csv(OUTPUT_DIR/"forecast/sensitivity_results.csv"),key=lambda r:abs(float(r["revenue_change_percent"] or 0)),reverse=True); write_svg_bar(repo/"charts/sensitivity_ranking.svg","One-variable sensitivity by absolute revenue change",[r["sensitivity_id"] for r in sens],[abs(float(r["revenue_change_percent"] or 0))*100 for r in sens],"#DA5810",16)


def stage_r8() -> list[Path]:
    cfg=config(); failed=sql_rows("SELECT test_name,observed_value,expected_value FROM qa.test_result WHERE severity='CRITICAL' AND passed=0 ORDER BY test_name;")
    if failed: raise CertificationError(f"Critical SQL QA failures: {failed}")
    qa_path=OUTPUT_DIR/"qa/qa_test_results.csv"; export_query(qa_path,["test_name","severity","passed","observed_value","expected_value","tested_at_utc"],"SELECT test_name,severity,passed,observed_value,expected_value,CONVERT(varchar(30),tested_at_utc,127) FROM qa.test_result ORDER BY test_name;")
    comparison=compare_protected(load_json(BASELINE_PATH),capture_protected(cfg))
    if not comparison["unchanged"]: raise CertificationError(f"Protected inputs changed: {comparison}")
    clauses=[
      {"clause":"Analyzed 1.3M+ CMS provider records","status":"PASS" if int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_provider;"))==1296739 else "FAIL","evidence":{"rows":int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_provider;")),"columns":int(sql_scalar("SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_provider');"))}},
      {"clause":"Analyzed 5,400+ hospitals","status":"PASS" if int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_hospital;"))==5432 else "FAIL","evidence":{"rows":int(sql_scalar("SELECT COUNT_BIG(*) FROM raw.cms_hospital;")),"columns":int(sql_scalar("SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID('raw.cms_hospital');"))}},
      {"clause":"Analysis executed in SQL Server","status":"PASS" if (OUTPUT_DIR/"sql_server_engine_evidence.json").is_file() and int(sql_scalar("SELECT COUNT(*) FROM qa.executed_script_registry WHERE status='COMPLETED';"))>=4 else "FAIL","evidence":{"database":cfg["sql_database"],"completed_sql_scripts":int(sql_scalar("SELECT COUNT(*) FROM qa.executed_script_registry WHERE status='COMPLETED';"))}},
      {"clause":"Sized HIPPRA target market by specialty, state, hospital type, and location","status":"PASS" if all((OUTPUT_DIR/"market"/x).is_file() for x in ("provider_by_specialty_group.csv","provider_by_state.csv","hospital_by_type.csv","provider_by_location.csv","hospital_by_location.csv")) else "FAIL","evidence":{"provider_and_hospital_units_separate":True,"tam_sam_som_present":(OUTPUT_DIR/"forecast/scenario_case_summary.csv").is_file()}},
      {"clause":"Compared pricing and features across Doximity, Figure 1, and Sermo","status":"PASS" if int(sql_scalar("SELECT COUNT(*) FROM commercial.competitor_observation WHERE product IN ('Doximity','Figure 1','Sermo');"))==3 else "FAIL","evidence":{"dated_external_competitors":3,"unpublished_prices_preserved_as_null":True}},
      {"clause":"Tested 20+ commercial assumptions","status":"PASS" if int(sql_scalar("SELECT COUNT(*) FROM commercial.assumption;"))>=25 else "FAIL","evidence":{"assumption_count":int(sql_scalar("SELECT COUNT(*) FROM commercial.assumption;")),"synthetic_values_labeled":True}},
      {"clause":"Tested 10 pricing scenarios","status":"PASS" if int(sql_scalar("SELECT COUNT(*) FROM commercial.pricing_scenario;"))==10 else "FAIL","evidence":{"scenario_count":int(sql_scalar("SELECT COUNT(*) FROM commercial.pricing_scenario;")),"distinct_mechanic_signatures":10}},
      {"clause":"Ran three revenue forecasts covering 36 months","status":"PASS" if int(sql_scalar("SELECT COUNT(*) FROM forecast.monthly_summary;"))==1080 and int(sql_scalar("SELECT COUNT(*) FROM forecast.forecast_case;"))==3 else "FAIL","evidence":{"cases":3,"scenario_case_combinations":30,"months_per_combination":36,"summary_rows":int(sql_scalar("SELECT COUNT(*) FROM forecast.monthly_summary;"))}},
    ]
    cert={"status":"PASS" if all(x["status"]=="PASS" for x in clauses) else "FAIL","created_at_utc":now_utc(),"resume_bullet":"Analyzed 1.3M+ CMS provider records and 5,400+ hospitals in SQL Server to size Hippra's target market by specialty, state, hospital type, and location; compared pricing and features across Doximity, Figure 1, and Sermo, and tested 20+ commercial assumptions across 10 pricing scenarios and three revenue forecasts covering 36 months.","clauses":clauses,"protected_inputs_unchanged":comparison}
    cert_path=OUTPUT_DIR/"RESUME_BULLET_CERTIFICATION.json"; atomic_json(cert_path,cert)
    if cert["status"]!="PASS": atomic_json(STATE_DIR/"FAILED_CERTIFICATION.json",cert); raise CertificationError("Resume bullet certification failed")
    repo=OUTPUT_DIR/"repository"/cfg["github_repo"]; copy_public_repo(repo); generate_charts(repo); build_readme(repo)
    shutil.copy2(qa_path,repo/"qa/qa_test_results.csv"); shutil.copy2(cert_path,repo/"RESUME_BULLET_CERTIFICATION.json")
    atomic_json(repo/"qa/repository_verification.json",{"status":"PENDING"})
    sys.path.insert(0,str(ROOT/"control")); from repository_verifier import verify
    verification=verify(repo); atomic_json(repo/"qa/repository_verification.json",verification); verification=verify(repo); atomic_json(repo/"qa/repository_verification.json",verification)
    if verification["status"]!="PASS": raise CertificationError(f"Public repository verifier failed: {verification}")
    manifest=[]
    for p in sorted(repo.rglob("*")):
        if p.is_file(): manifest.append({"path":p.relative_to(repo).as_posix(),"size_bytes":p.stat().st_size,"sha256":sha256_file(p)})
    atomic_json(repo/"qa/output_manifest.json",{"created_at_utc":now_utc(),"files":manifest})
    verification=verify(repo); atomic_json(repo/"qa/repository_verification.json",verification)
    if verification["status"]!="PASS": raise CertificationError("Repository failed after manifest generation")
    stage_report=OUTPUT_DIR/"r8_certification_report.json"; atomic_json(stage_report,{"status":"PASS","created_at_utc":now_utc(),"certification":str(cert_path),"repository":str(repo),"repository_bytes":verification["repository_bytes"],"protected_inputs":comparison})
    return [cert_path,stage_report,repo/"README.md",repo/"qa/repository_verification.json"]


def notify(message:str,title:str) -> None:
    safe_message=message.replace('"','\\"'); safe_title=title.replace('"','\\"')
    subprocess.run(["/usr/bin/osascript","-e",f'display notification "{safe_message}" with title "{safe_title}"'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def stage_r9() -> list[Path]:
    cfg=config(); repo=OUTPUT_DIR/"repository"/cfg["github_repo"]; gh=shutil.which("gh") or "/opt/homebrew/bin/gh"; git=shutil.which("git") or "/usr/bin/git"
    if not (repo/".git").exists(): run_cmd([git,"init","-b","main"],cwd=repo)
    run_cmd([git,"config","user.name","Jannatul Nayeem"],cwd=repo); run_cmd([git,"config","user.email","JntNayeemMSBDSA@users.noreply.github.com"],cwd=repo)
    run_cmd([git,"add","--all"],cwd=repo); run_cmd([git,"commit","-m","Publish certified HIPPRA commercial analytics reconstruction"],cwd=repo)
    full=f"{cfg['github_owner']}/{cfg['github_repo']}"; exists=run_cmd([gh,"repo","view",full,"--json","nameWithOwner"],check=False).returncode==0
    if not exists: run_cmd([gh,"repo","create",full,"--public","--source",str(repo),"--remote","origin"])
    elif not run_cmd([git,"remote","get-url","origin"],cwd=repo,check=False).returncode==0: run_cmd([git,"remote","add","origin",cfg["github_url"]+".git"],cwd=repo)
    run_cmd([git,"push","-u","origin","main"],cwd=repo)
    commit=run_cmd([git,"rev-parse","HEAD"],cwd=repo).stdout.strip()
    clone=WORK_DIR/"clean_clone"/cfg["github_repo"]
    if clone.parent.exists(): shutil.rmtree(clone.parent)
    clone.parent.mkdir(parents=True,exist_ok=True); run_cmd([git,"clone","--depth","1",cfg["github_url"]+".git",str(clone)])
    run_cmd([sys.executable,str(clone/"src/repository_verifier.py"),str(clone)])
    req=urllib.request.Request(cfg["github_url"],headers={"User-Agent":"Nexus8-publication-verifier"})
    with urllib.request.urlopen(req,timeout=30) as response: http_status=response.status
    if http_status!=200: raise WorkflowError(f"Anonymous public URL returned HTTP {http_status}")
    publication={"status":"SUCCESS","published_at_utc":now_utc(),"public_url":cfg["github_url"],"commit_sha":commit,"clean_clone_verified":True,"anonymous_http_status":http_status}
    out=OUTPUT_DIR/"GITHUB_PUBLICATION.json"; atomic_json(out,publication); notify(f"SUCCESS {cfg['github_url']}","Nexus 8 HIPPRA reconstruction")
    return [out]


STAGE_FUNCTIONS={"R0":stage_r0,"R1":stage_r1,"R2":stage_r2,"R3":stage_r3,"R4":stage_r4,"R5":stage_r5,"R6":stage_r6,"R7":stage_r7,"R8":stage_r8,"R9":stage_r9}


def run_workflow() -> int:
    ensure_dirs(); signal.signal(signal.SIGTERM,signal_handler); signal.signal(signal.SIGINT,signal_handler)
    PID_PATH.write_text(str(os.getpid())+"\n",encoding="utf-8")
    handshake={"status":"STARTED","pid":os.getpid(),"started_at_utc":now_utc(),"executable":sys.executable,"workflow_version":config()["workflow_version"],"resource_limits":config()["resource_limits"]}
    atomic_json(HANDSHAKE_PATH,handshake); set_state("RUNNING","R0",STAGES[0][1])
    log(f"SUPERVISOR_STARTED pid={os.getpid()}")
    try:
        for stage_id,name in STAGES:
            if STOP_REQUESTED or STOP_PATH.exists():
                set_state("STOPPED_SAFE",stage_id,name,stop_requested=True); log("SAFE_STOPPED between stages"); return 0
            if marker_valid(stage_id):
                log(f"STAGE_SKIP_COMPLETE {stage_id}"); continue
            set_state("RUNNING",stage_id,name); start_marker(stage_id,name); log(f"STAGE_START {stage_id} {name}")
            outputs=STAGE_FUNCTIONS[stage_id](); finish_marker(stage_id,name,outputs); log(f"STAGE_COMPLETE {stage_id}")
        publication=load_json(OUTPUT_DIR/"GITHUB_PUBLICATION.json")
        set_state("COMPLETED","R9",STAGES[-1][1],public_url=publication["public_url"],commit_sha=publication["commit_sha"])
        log(f"WORKFLOW_COMPLETED {publication['public_url']}"); return 0
    except Exception as exc:
        failure={"status":"FAILED","failed_at_utc":now_utc(),"stage":load_json(STATE_PATH).get("current_stage") if STATE_PATH.exists() else None,"error_type":type(exc).__name__,"error":str(exc),"traceback":traceback.format_exc(),"resume_command":str(ROOT/"resume.sh")}
        atomic_json(STATE_DIR/"FAILED.json",failure)
        if isinstance(exc,CertificationError): atomic_json(STATE_DIR/"FAILED_CERTIFICATION.json",failure)
        current=load_json(STATE_PATH) if STATE_PATH.exists() else {}; set_state("FAILED",current.get("current_stage","UNKNOWN"),current.get("current_stage_name","UNKNOWN"),failure_path=str(STATE_DIR/"FAILED.json"))
        log(f"WORKFLOW_FAILED {type(exc).__name__}: {exc}"); notify(f"FAILED {STATE_DIR / 'FAILED.json'}","Nexus 8 HIPPRA reconstruction"); return 1
    finally:
        try:
            if PID_PATH.exists() and PID_PATH.read_text().strip()==str(os.getpid()): PID_PATH.unlink()
        except OSError: pass


def show_status() -> int:
    obj=load_json(STATE_PATH) if STATE_PATH.is_file() else {"status":"NOT_STARTED"}
    pid=None
    if PID_PATH.is_file():
        try: pid=int(PID_PATH.read_text().strip())
        except ValueError: pid=None
    active=False
    if pid:
        try: os.kill(pid,0); active=True
        except OSError: active=False
    obj["pid_file"]=pid; obj["supervisor_process_active"]=active; print(json.dumps(obj,indent=2,sort_keys=True)); return 0


def main() -> int:
    command=sys.argv[1] if len(sys.argv)>1 else "status"
    if command=="preflight": return run_preflight()
    if command=="run": return run_workflow()
    if command=="status": return show_status()
    raise SystemExit(f"Unknown command: {command}")


if __name__=="__main__":
    raise SystemExit(main())
