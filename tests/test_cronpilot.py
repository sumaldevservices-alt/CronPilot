"""Tests for CronPilot schedules, config, history and the runner."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta

from cronpilot.config import (
    ConfigError,
    Job,
    add_job,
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


class ScheduleParsingTest(unittest.TestCase):
    def test_daily_cron(self):
        schedule = parse_schedule("0 3 * * *")
        after = datetime(2026, 1, 1, 2, 59, 30)
        self.assertEqual(schedule.next_run(after), datetime(2026, 1, 1, 3, 0))

    def test_every_15_minutes(self):
        schedule = parse_schedule("*/15 * * * *")
        after = datetime(2026, 6, 10, 10, 7)
        self.assertEqual(schedule.next_run(after), datetime(2026, 6, 10, 10, 15))

    def test_step_from_start(self):
        schedule = parse_schedule("5/20 * * * *")
        self.assertEqual(
            schedule.next_run(datetime(2026, 1, 1, 0, 0)),
            datetime(2026, 1, 1, 0, 5),
        )
        self.assertEqual(
            schedule.next_run(datetime(2026, 1, 1, 0, 5)),
            datetime(2026, 1, 1, 0, 25),
        )

    def test_weekday_names(self):
        schedule = parse_schedule("30 9 * * MON-FRI")
        # 2026-12-18 is a Friday; after 10:00 the next weekday run is Monday.
        after = datetime(2026, 12, 18, 10, 0)
        self.assertEqual(schedule.next_run(after), datetime(2026, 12, 21, 9, 30))

    def test_dom_or_dow(self):
        # As in Vixie cron, when both day-of-month and day-of-week are
        # restricted, a day matches if either matches.
        schedule = parse_schedule("0 0 13 * FRI")
        after = datetime(2026, 12, 1, 0, 0)  # Tuesday
        self.assertEqual(schedule.next_run(after), datetime(2026, 12, 4, 0, 0))

    def test_daily_time_special(self):
        schedule = parse_schedule("@daily 23:45")
        after = datetime(2026, 3, 1, 23, 50)
        self.assertEqual(schedule.next_run(after), datetime(2026, 3, 2, 23, 45))

    def test_hourly_special(self):
        schedule = parse_schedule("@hourly")
        self.assertEqual(
            schedule.next_run(datetime(2026, 1, 1, 10, 30)),
            datetime(2026, 1, 1, 11, 0),
        )

    def test_interval_schedule(self):
        schedule = parse_schedule("@every 90s")
        self.assertIsInstance(schedule, IntervalSchedule)
        self.assertEqual(schedule.interval_seconds, 90)
        after = datetime(2026, 1, 1, 0, 0)
        self.assertEqual(
            schedule.next_run(after), datetime(2026, 1, 1, 0, 1, 30)
        )

    def test_upcoming(self):
        times = upcoming("0 * * * *", datetime(2026, 1, 1, 10, 30), count=3)
        self.assertEqual(
            times,
            [
                datetime(2026, 1, 1, 11, 0),
                datetime(2026, 1, 1, 12, 0),
                datetime(2026, 1, 1, 13, 0),
            ],
        )

    def test_upcoming_interval(self):
        times = upcoming("@every 10m", datetime(2026, 1, 1, 10, 0), count=2)
        self.assertEqual(
            times,
            [datetime(2026, 1, 1, 10, 10), datetime(2026, 1, 1, 10, 20)],
        )

    def test_invalid_expressions(self):
        for expression in ["", "@every 0s", "@every 5x", "61 * * * *", "0 3 * *", "@daily 25:00"]:
            with self.subTest(expression=expression):
                with self.assertRaises(ScheduleError):
                    parse_schedule(expression)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "cronpilot.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_add_list_remove_roundtrip(self):
        job = Job(
            name="hello",
            schedule="@every 5m",
            command="echo hi",
            cwd=self._tmp.name,
            timeout=5,
            notify="https://hook.example/alert",
        )
        add_job(self.path, job)

        config = load_config(self.path)
        self.assertEqual(config.names(), ["hello"])
        loaded = config.get("hello")
        self.assertEqual(loaded.command, "echo hi")
        self.assertEqual(loaded.timeout, 5.0)
        self.assertEqual(loaded.notify, "https://hook.example/alert")
        self.assertTrue(loaded.enabled)

        remove_job(self.path, "hello")
        self.assertEqual(load_config(self.path).jobs, [])
        with self.assertRaises(ConfigError):
            remove_job(self.path, "hello")

    def test_reject_bad_jobs(self):
        with self.assertRaises(ConfigError):
            add_job(self.path, Job(name="bad name", schedule="@every 5m", command="echo"))
        with self.assertRaises(ConfigError):
            add_job(self.path, Job(name="x", schedule="every day", command="echo"))
        with self.assertRaises(ConfigError):
            add_job(self.path, Job(name="x", schedule="@every 5m", command=""))
        with self.assertRaises(ConfigError):
            add_job(
                self.path,
                Job(name="x", schedule="@every 5m", command="echo", timeout=0),
            )

        add_job(self.path, Job(name="dup", schedule="@every 5m", command="echo"))
        with self.assertRaises(ConfigError):
            add_job(self.path, Job(name="dup", schedule="@every 10m", command="echo"))


@unittest.skipIf(os.name == "nt", "runner tests use POSIX shell commands")
class RunnerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.history = History(os.path.join(self._tmp.name, "history.sqlite3"))
        self.alerts = []
        self.executor = Executor(
            self.history,
            notifier=lambda url, payload: self.alerts.append((url, payload)) or True,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_success_records_history(self):
        job = Job(name="echo", schedule="@every 1m", command="echo hello", timeout=10)
        result = self.executor.run(job)
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertIn("hello", result.output)

        recent = self.history.recent("echo")
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["exit_code"], 0)
        self.assertEqual(recent[0]["timed_out"], 0)
        self.assertEqual(self.alerts, [])

    def test_failure_triggers_webhook(self):
        job = Job(
            name="fails",
            schedule="@every 1m",
            command="exit 3",
            timeout=10,
            notify="https://hook.example/alert",
        )
        result = self.executor.run(job)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 3)

        self.assertEqual(len(self.alerts), 1)
        url, payload = self.alerts[0]
        self.assertEqual(url, "https://hook.example/alert")
        self.assertEqual(payload["job"], "fails")
        self.assertEqual(payload["exit_code"], 3)
        self.assertFalse(payload["timed_out"])

    def test_timeout_is_recorded(self):
        job = Job(
            name="slow",
            schedule="@every 1m",
            command="sleep 2",
            timeout=0.2,
            notify="https://hook.example/alert",
        )
        result = self.executor.run(job)
        self.assertTrue(result.timed_out)
        self.assertIsNone(result.exit_code)
        self.assertIn("timed out", result.output)

        recent = self.history.recent("slow")
        self.assertEqual(recent[0]["timed_out"], 1)
        self.assertEqual(len(self.alerts), 1)
        self.assertTrue(self.alerts[0][1]["timed_out"])


if __name__ == "__main__":
    unittest.main()
