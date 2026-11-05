"""Output layout per SPEC 8: Output/Game|Mods/<archive>--<id>/raw + reports; atomic writes."""
import hashlib
import json
import os
import pathlib
import time

def job_dir(output_root: pathlib.Path, archive_name: str, stable_id: str) -> pathlib.Path:
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in archive_name)
    d = output_root / f"{safe}--{stable_id}"
    (d / "raw").mkdir(parents=True, exist_ok=True)
    (d / "reports").mkdir(parents=True, exist_ok=True)
    return d

def _write_atomic(path: pathlib.Path, text: str) -> None:
    # 2026-11-01 (audit): the docstring promised atomic writes, but plain
    # write_text could leave a truncated report after a crash mid-write.
    # 2026-11-05 (review): fsync added — the same durability guarantee the
    # settings writer gives for files of the same class.
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{time.time_ns()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)

def write_reports(d: pathlib.Path, manifest: dict, validation: dict, log_lines: list,
                  manifest_name: str = "manifest.json") -> None:
    (d / "reports").mkdir(parents=True, exist_ok=True)
    _write_atomic(d / "reports" / manifest_name,
                  json.dumps(manifest, indent=1, ensure_ascii=False))
    _write_atomic(d / "reports" / "validation.json",
                  json.dumps(validation, indent=1, ensure_ascii=False))
    _write_atomic(d / "reports" / "log.txt",
                  "\n".join(log_lines) + "\n")

def new_job_id() -> str:
    return f"{int(time.time())}-{hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:6]}"
