import threading
import time
import unittest
from clipforge.export_queue import ExportQueue
from clipforge.timeline import Timeline, TimelineTrack, TimelineClip


class ExportQueueTests(unittest.TestCase):
    def test_jobs_run_serially_and_capture_failures(self):
        active = 0
        peak = 0
        lock = threading.Lock()
        def renderer(timeline, output, *, cancel_event, **options):
            nonlocal active, peak
            with lock:
                active += 1; peak = max(peak, active)
            time.sleep(.04)
            with lock: active -= 1
            if output == "bad.mp4": raise RuntimeError("encoder failed")
            return output
        queue = ExportQueue(renderer)
        try:
            timeline = Timeline()
            first = queue.submit(timeline, "good.mp4")
            second = queue.submit(timeline, "bad.mp4")
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                states = {job.id: job for job in queue.snapshot()}
                if states[first.id].status in {"completed", "failed", "cancelled"} and states[second.id].status in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(.02)
            states = {job.id: job for job in queue.snapshot()}
            self.assertEqual(states[first.id].status, "completed")
            self.assertEqual(states[second.id].status, "failed")
            self.assertIn("encoder failed", states[second.id].error)
            self.assertEqual(peak, 1)
        finally:
            queue.close()

    def test_queued_job_can_be_cancelled(self):
        gate = threading.Event()
        started = threading.Event()
        def renderer(timeline, output, *, cancel_event, **options):
            started.set()
            while not gate.wait(.01):
                if cancel_event.is_set(): raise RuntimeError("cancelled")
        queue = ExportQueue(renderer)
        try:
            first = queue.submit(Timeline(), "one.mp4")
            self.assertTrue(started.wait(1))
            second = queue.submit(Timeline(), "two.mp4")
            self.assertTrue(queue.cancel(second.id))
            gate.set()
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                states = {job.id: job for job in queue.snapshot()}
                if states[first.id].status == "completed" and states[second.id].status == "cancelled": break
                time.sleep(.02)
            states = {job.id: job for job in queue.snapshot()}
            self.assertEqual(states[second.id].status, "cancelled")
        finally:
            gate.set(); queue.close()

    def test_cancel_running_job_reaches_renderer_and_close_joins(self):
        started = threading.Event()
        def renderer(timeline, output, *, cancel_event, **options):
            started.set()
            while not cancel_event.wait(.01): pass
            raise RuntimeError("cancelled by event")
        queue = ExportQueue(renderer)
        job = queue.submit(Timeline(), "partial.mp4")
        self.assertTrue(started.wait(1))
        self.assertTrue(queue.cancel(job.id))
        queue.close(cancel_pending=True)
        state = queue.snapshot()[0]
        self.assertEqual(state.status, "cancelled")
        self.assertIsNotNone(state.finished_at)
        self.assertFalse(queue._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
