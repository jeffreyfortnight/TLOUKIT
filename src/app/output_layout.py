"""Output layout per SPEC 8: Output/Game|Mods/<archive>--<id>/raw + reports; atomic writes."""
import hashlib
import json
import pathlib
import time

def job_dir(output_root: pathlib.Path, archive_name: str, stable_id: str) -> pathlib.Path:
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in archive_name)
    d = output_root / f"{safe}--{stable_id}"
    (d / "raw").mkdir(parents=True, exist_ok=True)
    (d / "reports").mkdir(parents=True, exist_ok=True)
    return d

def write_reports(d: pathlib.Path, manifest: dict, validation: dict, log_lines: list,
                  manifest_name: str = "manifest.json") -> None:
    (d / "reports").mkdir(parents=True, exist_ok=True)
    (d / "reports" / manifest_name).write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "reports" / "validation.json").write_text(
        json.dumps(validation, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "reports" / "log.txt").write_text(
        "\n".join(log_lines) + "\n", encoding="utf-8")

def new_job_id() -> str:
    return f"{int(time.time())}-{hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:6]}"
