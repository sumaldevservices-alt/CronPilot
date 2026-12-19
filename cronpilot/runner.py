"""Run jobs with a timeout, record history and POST failure webhooks."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from cronpilot.config import Job

MAX_OUTPUT = 4000


@dataclass
class RunResult:
    job: str
    started_at: float
    finished_at: float
    duration_ms: int
    exit_code: Optional[int]
    timed_out: bool
    output: str

    @property
    def ok(self) -> bool:
        return not self.timed_out and self.exit_code == 0


def post_webhook(url: str, payload: Dict[str, Any], timeout: float = 5.0) -> bool:
    """POST a JSON payload to *url*. Returns True on 2xx, False on any error."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "CronPilot/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= getattr(response, "status", 0) < 300
    except Exception:
        return False


class Executor:
    """Run a :class:`Job`, store the result in history and notify on failure."""

    def __init__(
        self,
        history,
        notifier: Optional[Callable[[str, Dict[str, Any]], bool]] = post_webhook,
        clock: Callable[[], float] = time.time,
    ):
        self.history = history
        self.notifier = notifier
        self.clock = clock

    def run(self, job: Job) -> RunResult:
        started = self.clock()
        timed_out = False
        exit_code: Optional[int] = None
        output = ""

        try:
            proc = subprocess.run(
                job.command,
                shell=isinstance(job.command, str),
                cwd=job.cwd,
                capture_output=True,
                text=True,
                timeout=job.timeout,
            )
            exit_code = proc.returncode
            output = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = exc.stdout or ""
            stderr = exc.stderr or ""
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", "replace")
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", "replace")
            output = f"timed out after {job.timeout:g}s\n{stdout}{stderr}"
        except OSError as exc:
            exit_code = 127
            output = f"could not start command: {exc}"

        finished = self.clock()
        duration_ms = max(0, int((finished - started) * 1000))
        output = output[-MAX_OUTPUT:]

        self.history.record(
            job.name,
            int(started),
            int(finished),
            duration_ms,
            exit_code,
            timed_out,
            output,
        )

        result = RunResult(
            job=job.name,
            started_at=started,
            finished_at=finished,
            duration_ms=duration_ms,
            exit_code=exit_code,
            timed_out=timed_out,
            output=output,
        )

        if not result.ok and job.notify and self.notifier:
            self.notifier(
                job.notify,
                {
                    "job": job.name,
                    "exit_code": exit_code,
                    "timed_out": timed_out,
                    "duration_ms": duration_ms,
                    "started_at": int(started),
                    "finished_at": int(finished),
                    "output": output[-1000:],
                },
            )
        return result
