"""Load, validate and save CronPilot job definitions (cronpilot.json)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from cronpilot.schedule import ScheduleError, parse_schedule

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")
DEFAULT_CONFIG = "cronpilot.json"


class ConfigError(ValueError):
    """Raised when a config file or a job definition is invalid."""


@dataclass
class Job:
    name: str
    schedule: str
    command: Any
    cwd: Optional[str] = None
    timeout: float = 300.0
    enabled: bool = True
    notify: Optional[str] = None


@dataclass
class Config:
    jobs: List[Job] = field(default_factory=list)

    def get(self, name: str) -> Optional[Job]:
        for job in self.jobs:
            if job.name == name:
                return job
        return None

    def names(self) -> List[str]:
        return [job.name for job in self.jobs]


def default_config_path() -> str:
    return os.getenv("CRONPILOT_CONFIG") or DEFAULT_CONFIG


def default_history_path(config_path: Optional[str] = None) -> str:
    if os.getenv("CRONPILOT_DB"):
        return os.environ["CRONPILOT_DB"]
    config_path = config_path or default_config_path()
    folder = os.path.dirname(os.path.abspath(config_path))
    return os.path.join(folder, "cronpilot-history.sqlite3")


def _validate_job(data: Dict[str, Any]) -> Job:
    if not isinstance(data, dict):
        raise ConfigError("job must be a JSON object")
    name = str(data.get("name", "")).strip()
    if not NAME_RE.match(name):
        raise ConfigError(f"invalid job name: {name!r}")
    schedule = str(data.get("schedule", "")).strip()
    try:
        parse_schedule(schedule)
    except ScheduleError as exc:
        raise ConfigError(f"job {name}: {exc}")

    command = data.get("command")
    if isinstance(command, str):
        if not command.strip():
            raise ConfigError(f"job {name}: command must not be empty")
    elif isinstance(command, list) and command and all(
        isinstance(part, str) and part for part in command
    ):
        pass
    else:
        raise ConfigError(
            f"job {name}: command must be a non-empty string or list of strings"
        )

    cwd = data.get("cwd")
    if cwd is not None:
        cwd = str(cwd)
        if not os.path.isdir(cwd):
            raise ConfigError(f"job {name}: cwd does not exist: {cwd}")

    try:
        timeout = float(data.get("timeout", 300.0))
    except (TypeError, ValueError):
        raise ConfigError(f"job {name}: timeout must be a number")
    if timeout <= 0:
        raise ConfigError(f"job {name}: timeout must be positive")

    enabled = data.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError(f"job {name}: enabled must be true or false")

    notify = data.get("notify")
    if notify is not None:
        notify = str(notify).strip()
        if not notify.startswith(("http://", "https://")):
            raise ConfigError(f"job {name}: notify must be an http(s):// URL")

    return Job(
        name=name,
        schedule=schedule,
        command=command,
        cwd=cwd,
        timeout=timeout,
        enabled=enabled,
        notify=notify,
    )


def _job_to_dict(job: Job) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "name": job.name,
        "schedule": job.schedule,
        "command": job.command,
        "timeout": int(job.timeout) if float(job.timeout).is_integer() else job.timeout,
        "enabled": job.enabled,
    }
    if job.cwd:
        data["cwd"] = job.cwd
    if job.notify:
        data["notify"] = job.notify
    return data


def load_config(path: Optional[str] = None) -> Config:
    path = path or default_config_path()
    if not os.path.exists(path):
        return Config()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("jobs", []), list):
        raise ConfigError(f"{path} must be a JSON object with a 'jobs' list")
    jobs = [_validate_job(item) for item in data.get("jobs", [])]
    names = [job.name for job in jobs]
    if len(names) != len(set(names)):
        raise ConfigError("duplicate job names in config")
    return Config(jobs=jobs)


def save_config(path: str, config: Config) -> None:
    payload = {"jobs": [_job_to_dict(job) for job in config.jobs]}
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def add_job(path: str, job: Job) -> Config:
    validated = _validate_job(_job_to_dict(job))
    config = load_config(path)
    if config.get(validated.name):
        raise ConfigError(f"job already exists: {validated.name}")
    config.jobs.append(validated)
    save_config(path, config)
    return config


def remove_job(path: str, name: str) -> Config:
    config = load_config(path)
    if not config.get(name):
        raise ConfigError(f"no such job: {name}")
    config.jobs = [job for job in config.jobs if job.name != name]
    save_config(path, config)
    return config
