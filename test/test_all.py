"""Unit testy modelu, rozhraní, všech 5 scénářů VO1-R5X, multiprocessing, zámku a UI."""

import os
import shutil
import time
import unittest

from src.engine import InstanceLock, ParallelEngine
from src.main import read_number, run_application
from src.model import Doctor, HospitalScenario, MaxOneShiftPerDayRule, SchedulingRuleInterface, create_rule, format_schedule, load_scenario
from src.solver import generate_combinations


class FakeTerminal:
    """Simuluje uživatelský vstup a výstup v testech."""

    def __init__(self, answers: list):
        """Uloží seznam připravených vstupů."""
        self.answers = list(answers)
        self.outputs = []

    def read(self, prompt: str) -> str:
        """Vrátí další řádek simulovaného vstupu."""
        return self.answers.pop(0)

    def write(self, text: str):
        """Zaznamená vypsaný řádek."""
        self.outputs.append(text)


class TestScheduler(unittest.TestCase):
    """Ověřuje všechny klíčové funkce aplikace."""

    def setUp(self):
        """Vytvoří dočasný adresář pro logy a zámek."""
        self.work_directory = os.path.join("output", "test_temp")
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.work_directory)

    def tearDown(self):
        """Odstraní dočasný testovací adresář."""
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)

    def test_model_interface_and_all_five_scenarios(self):
        """Ověří Doctor, rozhraní pravidel, kombinace a paralelní řešení všech 5 scénářů VO1-R5X."""
        surgeon = Doctor("  Gabriela ", ["Chirurgie"])
        self.assertEqual(surgeon.name, "Gabriela")
        with self.assertRaises(ValueError):
            Doctor("")
        with self.assertRaises(ValueError):
            create_rule({"type": "UNKNOWN"})
        with self.assertRaises(NotImplementedError):
            SchedulingRuleInterface().is_partial_valid([], 0, None)
        self.assertEqual(len(list(generate_combinations(["A", "B", "C", "D"], 2))), 6)
        self.assertIn("Gabriela [chirurgie]", format_schedule(((0,), (1,)), HospitalScenario("Nemocnice", 1, [surgeon, Doctor("Adam")])))

        engine = ParallelEngine(self.work_directory)
        cases = (
            ("vo1_simple.json", "UNLIMITED", 10, 4, "COMPLETED"),
            ("vt2_availability.json", "LIMIT", 20, 20, "COMPLETED"),
            ("vu3_qualifications.json", "LIMIT", 10, 10, "COMPLETED"),
            ("o4v_four_weeks.json", "LIMIT", 1, 1, "COMPLETED"),
            ("r5x_shortage.json", "UNLIMITED", 10, 0, "INFEASIBLE"),
        )
        for filename, mode, limit_count, expected_count, expected_status in cases:
            scenario = load_scenario(os.path.join("config", filename))
            engine.start(scenario, worker_count=2, mode=mode, limit_count=limit_count)
            self.assertTrue(engine.wait(timeout=15.0))
            status = engine.get_status()
            self.assertEqual(status["status"], expected_status)
            self.assertEqual(status["found"], expected_count)
            self.assertEqual(len(engine.schedules), len(set(engine.schedules)))

    def test_pause_stop_timeout_lock_and_menu(self):
        """Ověří PAUSE/RESUME, STOP, TIMEOUT, log, binární lock.dat a konzolové spuštění."""
        doctors = [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril"), Doctor("David"), Doctor("Eva"), Doctor("Filip")]
        large = HospitalScenario("Velký", 7, doctors, 0, 2, 2, 2, 2, rules=[MaxOneShiftPerDayRule()])
        engine = ParallelEngine(self.work_directory)
        engine.start(large, worker_count=2, mode="UNLIMITED", max_stored=15)
        time.sleep(0.2)
        self.assertTrue(engine.pause())
        self.assertEqual(engine.get_status()["status"], "PAUSED")
        self.assertTrue(engine.resume())
        self.assertTrue(engine.stop())
        self.assertEqual(engine.get_status()["status"], "STOPPED")
        self.assertGreaterEqual(len(engine.logger.read_last(20)), 2)

        engine.start(large, worker_count=2, mode="TIMEOUT", timeout_seconds=0.35, max_stored=15)
        self.assertTrue(engine.wait(timeout=10.0))
        self.assertEqual(engine.get_status()["status"], "TIMEOUT")

        lock_path = os.path.join(self.work_directory, "lock.dat")
        lock = InstanceLock(lock_path)
        self.assertTrue(lock.acquire())
        self.assertFalse(InstanceLock(lock_path).acquire())
        self.assertEqual(run_application([], lock_path, FakeTerminal([]).read, FakeTerminal([]).write), 1)
        lock.release()

        terminal = FakeTerminal(["abc", "5"])
        self.assertEqual(read_number("Číslo", 1, 10, terminal.read, terminal.write), 5)
        app_terminal = FakeTerminal(["2", "1", "2", "10", "0"])
        self.assertEqual(run_application(["--unlock", "--config", os.path.join("config", "vo1_simple.json")], lock_path, app_terminal.read, app_terminal.write), 0)
        self.assertIn("Ukončeno.", app_terminal.outputs)


if __name__ == "__main__":
    unittest.main()
