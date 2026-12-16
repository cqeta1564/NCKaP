"""Unit testy paralelního enginu (multiprocessing), souborového zámku, logu a konzolové aplikace."""

import json
import os
import shutil
import time
import unittest

from src.main import ConsoleApp, InputReader, parse_arguments, run_application
from src.model import Doctor, HospitalScenario, SHIFT_NIGHT
from src.parallel import (
    MODE_LIMIT,
    MODE_TIMEOUT,
    MODE_UNLIMITED,
    ParallelCoordinator,
    STATUS_COMPLETED,
    STATUS_INFEASIBLE,
    STATUS_PAUSED,
    STATUS_STOPPED,
    STATUS_TIMEOUT,
)
from src.rules import DoctorAvailabilityRule, MaxOneShiftPerDayRule, RestAfterNightShiftRule
from src.solver import SequentialSolver
from src.storage import InstanceLock, export_schedules, load_app_settings, load_scenario


class TestParallelAndApplication(unittest.TestCase):
    """Ověřuje paralelní prohledávání, synchronizaci, lock.dat, exporty a konzolové rozhraní."""

    def setUp(self):
        """Vytvoří dočasný pracovní adresář pro logy a testovací soubory."""
        self.work_directory = os.path.join("output", "test_parallel_temp")
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.work_directory)

    def tearDown(self):
        """Odstraní dočasný testovací adresář."""
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)

    def test_parallel_unlimited_limit_pause_timeout_and_infeasible(self):
        """Ověří paralelní shodu se sekvenčním řešičem, LIMIT, PAUSE/RESUME, STOP, TIMEOUT i INFEASIBLE."""
        medium = HospitalScenario(
            "Paralelní test", 3, [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David")],
            rules=[MaxOneShiftPerDayRule(), RestAfterNightShiftRule(), DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT)],
        )
        sequential_schedules, sequential_count, unused_nodes = SequentialSolver(medium).solve(max_stored=5000)

        coordinator = ParallelCoordinator(self.work_directory)
        coordinator.configure(medium, worker_count=3, mode=MODE_UNLIMITED, max_stored_schedules=5000)
        self.assertTrue(coordinator.start())
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))
        self.assertEqual(coordinator.get_status()["status"], STATUS_COMPLETED)
        self.assertEqual(coordinator.get_status()["found_count"], sequential_count)
        self.assertEqual(set(coordinator.get_collected_schedules()), set(sequential_schedules))
        self.assertGreaterEqual(len(coordinator.activity_logger.read_recent_lines(50)), 4)

        coordinator.configure(medium, worker_count=3, mode=MODE_LIMIT, limit_count=7)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))
        self.assertEqual(coordinator.get_status()["found_count"], 7)
        self.assertEqual(len(set(coordinator.get_collected_schedules())), 7)

        large = HospitalScenario(
            "Velký", 7, [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva", "Filip")],
            0, 2, 2, 2, 2, rules=[MaxOneShiftPerDayRule()],
        )
        coordinator.configure(large, worker_count=2, mode=MODE_UNLIMITED, max_stored_schedules=20)
        coordinator.start()
        time.sleep(0.2)
        self.assertTrue(coordinator.pause())
        time.sleep(0.1)
        self.assertEqual(coordinator.get_status()["status"], STATUS_PAUSED)
        self.assertTrue(coordinator.resume())
        time.sleep(0.1)
        self.assertTrue(coordinator.stop())
        self.assertEqual(coordinator.get_status()["status"], STATUS_STOPPED)

        coordinator.configure(large, worker_count=2, mode=MODE_TIMEOUT, timeout_seconds=0.35, max_stored_schedules=15)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=10.0))
        self.assertEqual(coordinator.get_status()["status"], STATUS_TIMEOUT)
        self.assertGreater(coordinator.get_status()["found_count"], 0)

        coordinator.configure(HospitalScenario("Málo", 2, [Doctor("Adam")], rules=[MaxOneShiftPerDayRule()]), worker_count=2)
        coordinator.start()
        self.assertEqual(coordinator.get_status()["status"], STATUS_INFEASIBLE)

    def test_lock_exports_input_reader_and_console_app(self):
        """Ověří binární lock.dat, export TXT/JSON, čtečku vstupů a interaktivní běh aplikace."""
        lock_path = os.path.join(self.work_directory, "app_lock.dat")
        first_lock = InstanceLock(lock_path)
        second_lock = InstanceLock(lock_path)
        self.assertTrue(first_lock.acquire())
        self.assertFalse(second_lock.acquire())
        self.assertEqual(run_application([], lock_path, output_function=lambda unused_text: None), 1)
        first_lock.release()
        self.assertTrue(second_lock.acquire(force_unlock=True))
        second_lock.release()

        vo1_path = os.path.join("config", "vo1_simple.json")
        vo1 = load_scenario(vo1_path)
        schedules, unused_count, unused_nodes = SequentialSolver(vo1).solve()
        txt_path = os.path.join(self.work_directory, "out.txt")
        json_path = os.path.join(self.work_directory, "out.json")
        export_schedules(schedules, vo1, txt_path, "TXT")
        export_schedules(schedules, vo1, json_path, "JSON")
        with open(json_path, "r", encoding="utf-8") as exported:
            self.assertEqual(json.load(exported)["exported_schedules_count"], 4)
        self.assertTrue(os.path.isfile(txt_path))

        entries = iter(["abc", "99", "4", "bad", "LIMIT", "", "Text", "-1", "2,5"])
        errors = []
        reader = InputReader(lambda unused_prompt: next(entries), lambda text: errors.append(text))
        self.assertEqual(reader.read_integer("Číslo", 1, 10), 4)
        self.assertEqual(reader.read_choice("Režim", ("UNLIMITED", "LIMIT")), "LIMIT")
        self.assertEqual(reader.read_text("Název"), "Text")
        self.assertAlmostEqual(reader.read_positive_float("Čas"), 2.5)
        self.assertGreaterEqual(len(errors), 5)

        self.assertEqual(parse_arguments(["--unlock", "--config", vo1_path]), (True, vo1_path))
        outputs = []
        commands = iter(["2", "10", "9", "1", "8", "2", "LIMIT", "2", "1", "2", "6", "0"])
        app_reader = InputReader(lambda unused_prompt: next(commands), lambda text: outputs.append(text))
        coordinator = ParallelCoordinator(self.work_directory)
        ConsoleApp(coordinator, vo1, load_app_settings(os.path.join("config", "app_settings.json")), app_reader, lambda text: outputs.append(text), vo1_path).run()
        self.assertIn("IDLE", "\n".join(outputs))
        self.assertIn("čistě ukončena", "\n".join(outputs))


if __name__ == "__main__":
    unittest.main()
