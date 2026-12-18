"""Unit testy modelu, rozhraní, všech 5 scénářů VO1-R5X, multiprocessing, zámku a UI."""

import os
import shutil
import time
import unittest

from src.engine import ParallelEngine, acquire_file_lock, read_log_lines, release_file_lock
from src.main import read_number, run_application
from src.model import Doctor, HospitalRule, HospitalScenario, SchedulingRuleInterface, load_scenario
from src.solver import generate_combinations


class FakeTerminal:
    """Simuluje vstup a výstup v testech."""

    def __init__(self, answers: list):
        """Uloží připravené vstupy."""
        self.answers = list(answers)
        self.outputs = []

    def read(self, prompt: str) -> str:
        """Vrátí další řádek vstupu."""
        return self.answers.pop(0)

    def write(self, text: str):
        """Uloží vypsaný text."""
        self.outputs.append(text)


class TestScheduler(unittest.TestCase):
    """Ověřuje model, pravidla, všech 5 scénářů VO1-R5X, paralelismus, lock.dat i UI."""

    def setUp(self):
        """Vytvoří dočasný adresář pro logy a zámek."""
        self.work_directory = os.path.join("output", "test_temp")
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.work_directory)

    def tearDown(self):
        """Uklidí dočasný adresář."""
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)

    def test_all_five_scenarios_and_core(self):
        """Ověří Doctor, rozhraní pravidel, kombinace a paralelní vyřešení VO1 až R5X."""
        self.assertEqual(Doctor("  Adam ").name, "Adam")
        with self.assertRaises(ValueError):
            Doctor("")
        with self.assertRaises(ValueError):
            HospitalRule({"type": "UNKNOWN"})
        with self.assertRaises(NotImplementedError):
            SchedulingRuleInterface().is_valid([], 0, None)
        self.assertEqual(len(list(generate_combinations(["A", "B", "C", "D"], 2))), 6)

        engine = ParallelEngine(self.work_directory)
        for filename, mode, limit_count, expected_count, expected_status in (
            ("vo1_simple.json", "UNLIMITED", 10, 4, "COMPLETED"),
            ("vt2_availability.json", "LIMIT", 20, 20, "COMPLETED"),
            ("vu3_qualifications.json", "LIMIT", 10, 10, "COMPLETED"),
            ("o4v_four_weeks.json", "LIMIT", 1, 1, "COMPLETED"),
            ("r5x_shortage.json", "UNLIMITED", 10, 0, "INFEASIBLE"),
        ):
            scenario = load_scenario(os.path.join("config", filename))
            engine.start(scenario, worker_count=2, mode=mode, limit_count=limit_count)
            self.assertTrue(engine.wait(timeout=15.0))
            status = engine.get_status()
            self.assertEqual(status["status"], expected_status)
            self.assertEqual(status["found"], expected_count)
            self.assertEqual(len(engine.schedules), len(set(engine.schedules)))
            if engine.schedules:
                self.assertIn(scenario.hospital_name, scenario.format_schedule(engine.schedules[0]))

    def test_pause_timeout_lock_and_menu(self):
        """Ověří PAUSE/RESUME, STOP, TIMEOUT, log, binární lock.dat a konzolové menu."""
        large = HospitalScenario({
            "hospital_name": "Velký", "total_days": 7, "weekday_day_doctors": 2, "weekend_day_doctors": 2,
            "weekday_night_doctors": 2, "weekend_night_doctors": 2,
            "doctors": [{"name": "Adam"}, {"name": "Barbora"}, {"name": "Cyril"}, {"name": "David"}, {"name": "Eva"}, {"name": "Filip"}],
            "rules": [{"type": "MAX_ONE_SHIFT_PER_DAY"}],
        })
        engine = ParallelEngine(self.work_directory)
        engine.start(large, worker_count=2, mode="UNLIMITED", max_stored=15)
        time.sleep(0.2)
        self.assertTrue(engine.pause())
        self.assertEqual(engine.get_status()["status"], "PAUSED")
        self.assertTrue(engine.resume())
        self.assertTrue(engine.stop())
        self.assertEqual(engine.get_status()["status"], "STOPPED")
        self.assertGreaterEqual(len(read_log_lines(engine.log_path, 20)), 2)

        engine.start(large, worker_count=2, mode="TIMEOUT", timeout_seconds=0.35, max_stored=15)
        self.assertTrue(engine.wait(timeout=10.0))
        self.assertEqual(engine.get_status()["status"], "TIMEOUT")

        lock_path = os.path.join(self.work_directory, "lock.dat")
        self.assertTrue(acquire_file_lock(lock_path))
        self.assertFalse(acquire_file_lock(lock_path))
        self.assertEqual(run_application([], lock_path, FakeTerminal([]).read, FakeTerminal([]).write), 1)
        release_file_lock(lock_path)

        terminal = FakeTerminal(["abc", "5"])
        self.assertEqual(read_number("Číslo", 1, 10, terminal.read, terminal.write), 5)
        app_terminal = FakeTerminal(["3", "4", "6", "7", "8", "2", "2", "4", "9", "0", "1", "2", "10", "0"])
        self.assertEqual(run_application(["--unlock", "--config", os.path.join("config", "vo1_simple.json")], lock_path, app_terminal.read, app_terminal.write), 0)
        self.assertIn("Ukončeno.", app_terminal.outputs)


if __name__ == "__main__":
    unittest.main()
