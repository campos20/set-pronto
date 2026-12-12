import sys
import threading
import time
from pathlib import Path

import pytest

from set_pronto.core import db
from set_pronto.jobs import repo
from set_pronto.jobs.scheduler import Scheduler

FAKE = str(Path(__file__).with_name("fake_job.py"))
ROOT = str(Path(__file__).parents[1])


class Harness:
    def __init__(self, tmp_path, slots=None):
        self.database = db.Database(tmp_path / "x.sqlite3")
        db.migrate(self.database.conn())
        self.events = []
        self.lock = threading.Lock()
        self.scheduler = Scheduler(self.database, self._publish, command=self._command, slots=slots)

    def _publish(self, e):
        with self.lock:
            self.events.append(e)

    def _command(self, job_id):
        payload = repo.get_job(self.database.conn(), job_id)["payload"]
        behavior = "ok" if payload.get("force_cpu") else payload["behavior"]
        return [sys.executable, FAKE, behavior, ROOT]

    def add(self, behavior, job_type="import", depends_on=None):
        return repo.create_job(
            self.database.conn(), job_type, {"behavior": behavior}, depends_on=depends_on
        )

    def job(self, job_id):
        return repo.get_job(self.database.conn(), job_id)

    def wait(self, job_id, *statuses, timeout=15):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.job(job_id)
            if job["status"] in statuses:
                return job
            self.scheduler.wake()
            time.sleep(0.05)
        raise AssertionError(f"job stuck in {self.job(job_id)['status']}")


@pytest.fixture
def h(tmp_path):
    harness = Harness(tmp_path)
    harness.scheduler.start()
    yield harness
    harness.scheduler.stop()
    harness.database.close()


def test_success_failure_and_crash(h):
    ok, fail, crash = h.add("ok"), h.add("fail"), h.add("crash")
    assert h.wait(ok, "done")["result"] == {"ok": True}
    assert h.wait(ok, "done")["progress"] == 1
    assert h.wait(fail, "failed")["error_code"] == "audio_unreadable"
    assert h.wait(crash, "failed")["error_code"] == "job_crashed"
    assert any(e["type"] == "job_progress" for e in h.events)
    assert any(e["type"] == "library_changed" for e in h.events)  # import finished


def test_dependencies_wait_then_fail_together(h):
    first = h.add("ok")
    second = h.add("ok", depends_on=[first])
    assert h.wait(second, "done")
    assert h.job(first)["finished_at"] <= h.job(second)["started_at"]
    bad = h.add("fail")
    blocked = h.add("ok", depends_on=[bad])
    assert h.wait(blocked, "failed")["error_code"] == "dependency_failed"


def test_cancel_running_and_its_dependents(h):
    slow = h.add("sleep", job_type="separate")
    waiting = h.add("ok", depends_on=[slow])
    h.wait(slow, "running")
    h.scheduler.cancel(slow)
    assert h.wait(slow, "cancelled")
    assert h.wait(waiting, "cancelled")


def test_retry_requeues_job_and_blocked_dependents(h):
    bad = h.add("fail")
    blocked = h.add("ok", depends_on=[bad])
    h.wait(blocked, "failed")
    # Make the retried job succeed this time.
    h.database.conn().execute(
        'UPDATE jobs SET payload_json = \'{"behavior": "ok"}\' WHERE id = ?', (bad,)
    )
    h.scheduler.retry(bad)
    assert h.wait(bad, "done")["attempts"] == 2
    assert h.wait(blocked, "done")


def test_heavy_slot_runs_one_at_a_time(h):
    a = h.add("sleep", job_type="separate")
    b = h.add("sleep", job_type="separate")
    h.wait(a, "running")
    time.sleep(0.5)
    assert h.job(b)["status"] == "queued"
    h.scheduler.cancel(a)
    h.wait(b, "running")
    h.scheduler.cancel(b)
    h.wait(b, "cancelled")


def test_running_jobs_resume_after_restart(tmp_path):
    first = Harness(tmp_path)
    first.scheduler.start()
    job = first.add("sleep", job_type="separate")
    first.wait(job, "running")
    first.scheduler.stop()  # app quits mid-job
    assert first.job(job)["status"] == "running"

    second = Harness(tmp_path)
    second.database.conn().execute(
        'UPDATE jobs SET payload_json = \'{"behavior": "ok"}\' WHERE id = ?', (job,)
    )
    second.scheduler.start()
    try:
        assert second.wait(job, "done")["attempts"] == 2
    finally:
        second.scheduler.stop()


def test_crashed_separation_is_retried_once_on_cpu(h):
    sep = h.add("crash", job_type="separate")
    job = h.wait(sep, "done")
    assert job["payload"]["force_cpu"] is True
    assert job["attempts"] == 2


def test_handled_separation_errors_are_not_retried(h):
    sep = h.add("fail", job_type="separate")
    job = h.wait(sep, "failed")
    assert job["error_code"] == "audio_unreadable" and job["attempts"] == 1


def test_stop_waits_for_a_job_that_is_just_finishing(h):
    """The database is closed right after stop(): nothing may still be using it."""
    finishing = threading.Event()
    watchers = []

    def slow_publish(event):
        if event["type"] == "job" and event["job"]["status"] == "done":
            watchers.append(threading.current_thread())
            finishing.set()
            time.sleep(0.5)

    h.scheduler.publish = slow_publish
    h.add("ok")
    h.scheduler.wake()
    assert finishing.wait(15)
    h.scheduler.stop()
    assert not watchers[0].is_alive()
