"""Unit testy fyzicky paralelního výpočetního enginu, synchronizace, limitů, pauzy a logování."""

import multiprocessing
import os
import shutil
import time
import unittest

from src.engine.parallel_coordinator import (
    ParallelCoordinator,
    STATUS_COMPLETED,
    STATUS_INFEASIBLE,
    STATUS_PAUSED,
    STATUS_STOPPED,
    STATUS_TIMEOUT,
)
from src.engine.sequential_solver import SequentialSolver
from src.engine.worker_process import (
    MODE_LIMIT,
    MODE_TIMEOUT,
    MODE_UNLIMITED,
    WORKER_FINISHED,
    WORKER_IDLE,
    WorkerProcess,
)
from src.model.doctor import Doctor, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.rules.rules import DoctorAvailabilityRule, MaxOneShiftPerDayRule, RestAfterNightShiftRule
from src.storage.activity_logger import ActivityLogger


class TestParallelEngine(unittest.TestCase):
    """Ověřuje paralelní prohledávání bez duplicit, LIMIT, TIMEOUT, PAUSE/RESUME, STOP a logy."""

    def setUp(self):
        """Vytvoří dočasnou testovací složku pro logy paralelních běhů."""
        self.test_log_directory = os.path.join("logs", "test_parallel_runs")
        if os.path.isdir(self.test_log_directory):
            shutil.rmtree(self.test_log_directory)
        if not os.path.isdir("logs"):
            os.mkdir("logs")
        os.mkdir(self.test_log_directory)

    def tearDown(self):
        """Odstraní dočasnou testovací složku logů."""
        if os.path.isdir(self.test_log_directory):
            shutil.rmtree(self.test_log_directory)

    @staticmethod
    def _build_medium_scenario(total_days: int = 4) -> HospitalScenario:
        """Vytvoří testovací scénář pro srovnání sekvenčního a paralelního běhu."""
        doctors = [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David")]
        rules = [MaxOneShiftPerDayRule(), RestAfterNightShiftRule(), DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT)]
        return HospitalScenario("Paralelní test", total_days, doctors, rules=rules)

    @staticmethod
    def _build_large_scenario() -> HospitalScenario:
        """Vytvoří scénář s velkým stavovým prostorem pro testy PAUSE, STOP a TIMEOUT."""
        doctors = [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva", "Filip")]
        return HospitalScenario("Velký stavový prostor", 7, doctors, 0, 2, 2, 2, 2, rules=[MaxOneShiftPerDayRule()])

    def test_parallel_unlimited_matches_sequential_without_duplicates(self):
        """Ověří shodu paralelního běhu na více procesech se sekvenčním řešičem bez duplicit."""
        scenario = self._build_medium_scenario(total_days=3)
        sequential_schedules, sequential_count, unused_nodes = SequentialSolver(scenario).solve(max_stored_schedules=5000)

        coordinator = ParallelCoordinator(log_directory=self.test_log_directory)
        coordinator.configure(scenario, worker_count=3, mode=MODE_UNLIMITED, max_stored_schedules=5000)
        self.assertTrue(coordinator.start())
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))

        parallel_schedules = coordinator.get_collected_schedules()
        self.assertEqual(coordinator.get_status()["status"], STATUS_COMPLETED)
        self.assertEqual(coordinator.get_status()["found_count"], sequential_count)
        self.assertEqual(set(parallel_schedules), set(sequential_schedules))
        self.assertGreaterEqual(len(coordinator.activity_logger.read_recent_lines(100)), 4)

    def test_parallel_limit_mode_stops_at_exact_count(self):
        """Ověří, že více procesů v režimu LIMIT N atomicky nepřekročí požadovaný počet N."""
        coordinator = ParallelCoordinator(log_directory=self.test_log_directory)
        coordinator.configure(self._build_medium_scenario(4), worker_count=3, mode=MODE_LIMIT, limit_count=7)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))

        collected = coordinator.get_collected_schedules()
        self.assertEqual(coordinator.get_status()["status"], STATUS_COMPLETED)
        self.assertEqual(coordinator.get_status()["found_count"], 7)
        self.assertEqual(len(set(collected)), 7)

    def test_parallel_pause_resume_stop_and_timeout(self):
        """Ověří interaktivní PAUSE, RESUME, STOP i automatické zastavení v režimu TIMEOUT."""
        large_scenario = self._build_large_scenario()
        coordinator = ParallelCoordinator(log_directory=self.test_log_directory)
        coordinator.configure(large_scenario, worker_count=2, mode=MODE_UNLIMITED, max_stored_schedules=20)
        coordinator.start()
        time.sleep(0.25)

        self.assertTrue(coordinator.pause())
        time.sleep(0.15)
        paused_status = coordinator.get_status()
        self.assertEqual(paused_status["status"], STATUS_PAUSED)
        count_at_pause = paused_status["found_count"]
        time.sleep(0.15)
        self.assertEqual(coordinator.get_status()["found_count"], count_at_pause)

        self.assertTrue(coordinator.resume())
        time.sleep(0.15)
        self.assertTrue(coordinator.stop())
        self.assertEqual(coordinator.get_status()["status"], STATUS_STOPPED)
        self.assertFalse(coordinator.is_active())

        timeout_coordinator = ParallelCoordinator(log_directory=self.test_log_directory)
        timeout_coordinator.configure(large_scenario, worker_count=2, mode=MODE_TIMEOUT, timeout_seconds=0.35, max_stored_schedules=15)
        timeout_coordinator.start()
        self.assertTrue(timeout_coordinator.wait_until_finished(timeout=10.0))
        self.assertEqual(timeout_coordinator.get_status()["status"], STATUS_TIMEOUT)
        self.assertGreater(timeout_coordinator.get_status()["found_count"], 0)

    def test_infeasible_direct_worker_run_and_restart(self):
        """Ověří stav INFEASIBLE, přímý běh WorkerProcess.run, validace a restart koordinátoru."""
        infeasible = HospitalScenario("Málo lékařů", 2, [Doctor("Adam")], rules=[MaxOneShiftPerDayRule()])
        coordinator = ParallelCoordinator(log_directory=self.test_log_directory)
        coordinator.configure(infeasible, worker_count=2)
        coordinator.start()
        self.assertEqual(coordinator.get_status()["status"], STATUS_INFEASIBLE)

        scenario = HospitalScenario("VO1", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])
        prefixes, start_slot, unused_nodes = SequentialSolver(scenario).generate_prefixes(2, 1)
        task_queue = multiprocessing.Queue()
        result_queue = multiprocessing.Queue()
        for index in range(len(prefixes)):
            task_queue.put((index + 1, prefixes[index]))
        task_queue.put(None)

        run_event = multiprocessing.Event()
        run_event.set()
        shared_channels = {
            "task_queue": task_queue,
            "result_queue": result_queue,
            "run_event": run_event,
            "stop_event": multiprocessing.Event(),
            "found_count": multiprocessing.Value("q", 0),
            "stored_count": multiprocessing.Value("i", 0),
            "completed_tasks_count": multiprocessing.Value("i", 0),
            "worker_states": multiprocessing.Array("i", [WORKER_IDLE]),
            "worker_current_task": multiprocessing.Array("i", [-1]),
            "worker_visited_nodes": multiprocessing.Array("q", [0]),
            "worker_found_schedules": multiprocessing.Array("q", [0]),
            "worker_pids": multiprocessing.Array("i", [0]),
        }
        worker = WorkerProcess(
            0, scenario, start_slot,
            {"mode": MODE_LIMIT, "limit_count": 4, "max_stored_schedules": 4},
            shared_channels,
            ActivityLogger(os.path.join(self.test_log_directory, "direct_worker.log")),
        )
        worker.run()
        self.assertEqual(shared_channels["found_count"].value, 4)
        self.assertEqual(shared_channels["worker_states"][0], WORKER_FINISHED)
        while not result_queue.empty():
            result_queue.get_nowait()
        task_queue.close()
        result_queue.close()

        with self.assertRaises(ValueError):
            coordinator.configure(scenario, worker_count=0)
        with self.assertRaises(ValueError):
            coordinator.configure(scenario, worker_count=1, mode="INVALID_MODE")
        coordinator.configure(scenario, worker_count=2, mode=MODE_UNLIMITED)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=10.0))
        self.assertTrue(coordinator.restart())
        self.assertTrue(coordinator.wait_until_finished(timeout=10.0))
        self.assertEqual(coordinator.get_status()["found_count"], 4)


if __name__ == "__main__":
    unittest.main()
