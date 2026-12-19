"""Command-line interface for CronPilot."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta
from typing import Dict

from cronpilot.config import (
    ConfigError,
    Job,
    add_job,
    default_config_path,
    default_history_path,
    load_config,
    remove_job,
)
from cronpilot.history import History
from cronpilot.runner import Executor
from cronpilot.schedule import (
    IntervalSchedule,
    ScheduleError,
    parse_schedule,
    upcoming,
)

TS = "%Y-%m-%d %H:%M:%S"


def format_ts(value) -> str:
    try:
        return datetime.fromtimestamp(int(value)).strftime(TS)
    except (TypeError, ValueError, OSError, OverflowError):
        return str(value)


def cmd_list(args) -> int:
    path = args.config or default_config_path()
    try:
        config = load_config(path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not config.jobs:
        print(f"No jobs in {path}. Add one with: python -m cronpilot add ...")
        return 0
    print(f"{'NAME':<24} {'SCHEDULE':<22} {'STATE':<8} COMMAND")
    print("-" * 88)
    for job in config.jobs:
        command = job.command if isinstance(job.command, str) else " ".join(job.command)
        state = "enabled" if job.enabled else "disabled"
        print(f"{job.name:<24} {job.schedule:<22} {state:<8} {command}")
    return 0


def cmd_add(args) -> int:
    path = args.config or default_config_path()
    job = Job(
        name=args.name,
        schedule=args.schedule,
        command=args.command,
        cwd=args.cwd,
        timeout=args.timeout,
        enabled=not args.disabled,
        notify=args.notify,
    )
    try:
        add_job(path, job)
        schedule = parse_schedule(args.schedule)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Added job {args.name!r} to {path}")
    if isinstance(schedule, IntervalSchedule):
        print(f"Runs every {schedule.interval_seconds}s")
    else:
        first = upcoming(args.schedule, datetime.now(), count=1)
        if first:
            print(f"Next run: {first[0].strftime(TS)}")
    return 0


def cmd_remove(args) -> int:
    path = args.config or default_config_path()
    try:
        remove_job(path, args.name)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Removed job {args.name!r} from {path}")
    return 0


def cmd_test(args) -> int:
    path = args.config or default_config_path()
    try:
        config = load_config(path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    job = config.get(args.name)
    if not job:
        print(f"error: no such job: {args.name}", file=sys.stderr)
        return 1
    try:
        times = upcoming(job.schedule, datetime.now(), count=args.count)
    except ScheduleError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Job {job.name} — schedule {job.schedule!r}")
    if isinstance(parse_schedule(job.schedule), IntervalSchedule):
        print(f"Every {parse_schedule(job.schedule).interval_seconds}s")
    for moment in times:
        print(f"  {moment.strftime(TS)}")
    return 0


def cmd_run_now(args) -> int:
    path = args.config or default_config_path()
    try:
        config = load_config(path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    job = config.get(args.name)
    if not job:
        print(f"error: no such job: {args.name}", file=sys.stderr)
        return 1
    history = History(default_history_path(path))
    result = Executor(history).run(job)
    if result.ok:
        status = "ok"
    elif result.timed_out:
        status = "timed out"
    else:
        status = f"exit {result.exit_code}"
    print(f"{job.name}: {status} in {result.duration_ms} ms")
    if result.output.strip():
        print("-" * 40)
        print(result.output.rstrip())
    return 0 if result.ok else 1


def cmd_history(args) -> int:
    path = args.config or default_config_path()
    history = History(default_history_path(path))
    rows = history.recent(job=args.job, limit=args.limit)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print("No runs recorded yet.")
        return 0
    print(f"{'STARTED':<20} {'JOB':<20} {'RESULT':<10} {'DURATION':>10}")
    print("-" * 66)
    for row in rows:
        if row["timed_out"]:
            status = "timeout"
        elif row["exit_code"] == 0:
            status = "ok"
        else:
            status = f"exit {row['exit_code']}"
        print(
            f"{format_ts(row['started_at']):<20} {row['job']:<20} "
            f"{status:<10} {row['duration_ms']:>8} ms"
        )
    return 0


def _daemon_loop(config_path: str, history_path: str) -> int:
    config = None
    mtime = None
    next_runs: Dict[str, datetime] = {}
    schedules: Dict[str, object] = {}
    history = History(history_path)
    executor = Executor(history)

    print(f"CronPilot daemon started — config: {config_path}")
    print(f"History: {history_path}")

    try:
        while True:
            current_mtime = (
                os.path.getmtime(config_path) if os.path.exists(config_path) else None
            )
            if current_mtime != mtime:
                mtime = current_mtime
                next_runs.clear()
                schedules.clear()
                try:
                    config = load_config(config_path)
                except ConfigError as exc:
                    print(f"config error: {exc}", file=sys.stderr)
                    config = None
                if config is not None:
                    now = datetime.now()
                    print(f"Loaded {len(config.jobs)} job(s) from {config_path}")
                    for job in config.jobs:
                        if not job.enabled:
                            continue
                        try:
                            schedule = parse_schedule(job.schedule)
                        except ScheduleError as exc:
                            print(f"job {job.name}: {exc}", file=sys.stderr)
                            continue
                        schedules[job.name] = schedule
                        if isinstance(schedule, IntervalSchedule):
                            when = now + timedelta(seconds=schedule.interval_seconds)
                        else:
                            when = schedule.next_run(now)
                        next_runs[job.name] = when
                        print(
                            f"  {job.name:<24} next run {when.strftime(TS)}"
                        )

            now = datetime.now()
            due = sorted(name for name, when in next_runs.items() if when <= now)
            for name in due:
                job = config.get(name) if config is not None else None
                if job is None or not job.enabled:
                    next_runs.pop(name, None)
                    schedules.pop(name, None)
                    continue
                result = executor.run(job)
                if result.ok:
                    status = "ok"
                elif result.timed_out:
                    status = "timeout"
                else:
                    status = f"exit {result.exit_code}"
                print(
                    f"[{now.strftime(TS)}] {name}: {status} in "
                    f"{result.duration_ms} ms"
                )
                schedule = schedules.get(name)
                if isinstance(schedule, IntervalSchedule):
                    next_runs[name] = datetime.now() + timedelta(
                        seconds=schedule.interval_seconds
                    )
                elif schedule is not None:
                    next_runs[name] = schedule.next_run(datetime.now())
                else:
                    next_runs.pop(name, None)

            time.sleep(0.5 if next_runs else 1.0)
    except KeyboardInterrupt:
        print("\nCronPilot daemon stopped")
        return 0


def cmd_daemon(args) -> int:
    config_path = args.config or default_config_path()
    history_path = default_history_path(config_path)
    return _daemon_loop(config_path, history_path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="cronpilot",
        description="CronPilot — a tiny, dependency-free VPS scheduler",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def with_config(p):
        p.add_argument("--config", default=None, help="Path to cronpilot.json")
        return p

    p_list = with_config(sub.add_parser("list", help="List configured jobs"))
    p_list.set_defaults(func=cmd_list)

    p_add = with_config(sub.add_parser("add", help="Add a job to the config file"))
    p_add.add_argument("name")
    p_add.add_argument("--schedule", required=True, help='e.g. "0 3 * * *" or "@every 15m"')
    p_add.add_argument("--command", required=True, help="Shell command or script to run")
    p_add.add_argument("--cwd", default=None, help="Working directory")
    p_add.add_argument("--timeout", type=float, default=300.0, help="Timeout in seconds")
    p_add.add_argument("--notify", default=None, help="Webhook URL called on failure")
    p_add.add_argument("--disabled", action="store_true", help="Add the job disabled")
    p_add.set_defaults(func=cmd_add)

    p_remove = with_config(sub.add_parser("remove", help="Remove a job"))
    p_remove.add_argument("name")
    p_remove.set_defaults(func=cmd_remove)

    p_test = with_config(
        sub.add_parser("test", help="Validate a schedule and preview upcoming runs")
    )
    p_test.add_argument("name")
    p_test.add_argument("--count", type=int, default=5)
    p_test.set_defaults(func=cmd_test)

    p_run = with_config(sub.add_parser("run-now", help="Run a job immediately"))
    p_run.add_argument("name")
    p_run.set_defaults(func=cmd_run_now)

    p_hist = with_config(sub.add_parser("history", help="Show recent runs"))
    p_hist.add_argument("--job", default=None)
    p_hist.add_argument("--limit", type=int, default=20)
    p_hist.add_argument("--json", action="store_true")
    p_hist.set_defaults(func=cmd_history)

    p_daemon = with_config(sub.add_parser("daemon", help="Run the scheduler loop"))
    p_daemon.set_defaults(func=cmd_daemon)

    args = parser.parse_args(argv)
    return args.func(args)
