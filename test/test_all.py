"""Unit a integrační testy aplikace (model, pravidla, VO1-R5X, multiprocessing, zámek, UI)."""

import os
import shutil
import time
import unittest

from src.main import read_choice, read_integer, run_application
from src.model import Doctor, HospitalScenario, format_schedule
from src.parallel import MODE_LIMIT, MODE_TIMEOUT, MODE_UNLIMITED, ParallelCoordinator
from src.rules import MaxOneShiftPerDayRule, SchedulingRuleInterface, create_rule
from src.solver import generate_combinations
from src.storage import InstanceLock, load_scenario


class FakeTerminal:
    """Simuluje uživatelský vstup a výstup v testech."""

    def __init__(self, answers: list):
        """Uloží předem připravené vstupy."""
        self.answers = list(answers)
        self.outputs = []

    def read(self, prompt: str) -> str:
        """Vrátí další připravený řádek vstupu."""
        return self.answers.pop(0)

    def write(self, text: str):
        """Zaznamená vypsaný text."""
        self.outputs.append(text)


class TestHospitalScheduler(unittest.TestCase):
    """Ověřuje model, rozhraní pravidel, scénáře VO1-R5X, paralelismus, lock.dat i UI."""

    def setUp(self):
        """Vytvoří dočasný pracovní adresář pro logy a zámek."""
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

    def test_model_interface_and_combinations(self):
        """Ověří zapouzdření Doctor, NotImplementedError na rozhraní, továrnu a kombinace."""
        surgeon = Doctor("  Gabriela ", ["Chirurgie"])
        self.assertEqual(surgeon.name, "Gabriela")
        self.assertTrue(surgeon.has_qualification("chirurgie"))
        with self.assertRaises(ValueError):
            Doctor("")
        with self.assertRaises(ValueError):
            create_rule({"type": "UNKNOWN"})

        interface = SchedulingRuleInterface()
        scenario = HospitalScenario("Oddělení", 1, [surgeon, Doctor("Adam")])
        with self.assertRaises(NotImplementedError):
            interface.is_doctor_allowed(0, 0, scenario)
        with self.assertRaises(NotImplementedError):
            interface.is_partial_valid([(0,)], 0, scenario)

        self.assertIn("Gabriela [chirurgie]", format_schedule(((0,), (1,)), scenario))
        self.assertEqual(len(list(generate_combinations(["A", "B", "C", "D"], 2))), 6)
        with self.assertRaises(ValueError):
            list(generate_combinations(["A"], -1))

    def test_all_five_moodle_scenarios_parallel(self):
        """Ověří paralelní vyřešení všech 5 JSON scénářů VO1 až R5X bez duplicit."""
        coordinator = ParallelCoordinator(self.work_directory)
        cases = (
            ("vo1_simple.json", MODE_UNLIMITED, 10, 4, "COMPLETED"),
            ("vt2_availability.json", MODE_LIMIT, 20, 20, "COMPLETED"),
            ("vu3_qualifications.json", MODE_LIMIT, 10, 10, "COMPLETED"),
            ("o4v_four_weeks.json", MODE_LIMIT, 1, 1, "COMPLETED"),
            ("r5x_shortage.json", MODE_UNLIMITED, 10, 0, "INFEASIBLE"),
        )
        for filename, mode, limit_count, expected_count, expected_status in cases:
            scenario = load_scenario(os.path.join("config", filename))
            coordinator.start(scenario, worker_count=2, mode=mode, limit_count=limit_count)
            self.assertTrue(coordinator.wait(timeout=15.0))
            status = coordinator.get_status()
            self.assertEqual(status["status"], expected_status)
            self.assertEqual(status["found"], expected_count)
            self.assertEqual(len(coordinator.schedules), len(set(coordinator.schedules)))
            for schedule in coordinator.schedules:
                for slot_index in range(scenario.total_slots):
                    for rule in scenario.rules:
                        self.assertTrue(rule.is_partial_valid(list(schedule), slot_index, scenario))

    def test_pause_resume_stop_timeout_lock_and_app(self):
        """Ověří PAUSE/RESUME, STOP, TIMEOUT, log, binární lock.dat a konzolové spuštění."""
        doctors = [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril"), Doctor("David"), Doctor("Eva"), Doctor("Filip")]
        large = HospitalScenario("Velký", 7, doctors, 0, 2, 2, 2, 2, rules=[MaxOneShiftPerDayRule()])
        coordinator = ParallelCoordinator(self.work_directory)
        coordinator.start(large, worker_count=2, mode=MODE_UNLIMITED, max_stored=15)
        time.sleep(0.2)
        self.assertTrue(coordinator.pause())
        self.assertEqual(coordinator.get_status()["status"], "PAUSED")
        self.assertTrue(coordinator.resume())
        self.assertTrue(coordinator.stop())
        self.assertEqual(coordinator.get_status()["status"], "STOPPED")
        self.assertGreaterEqual(len(coordinator.activity_logger.read_recent_lines(50)), 2)

        coordinator.start(large, worker_count=2, mode=MODE_TIMEOUT, timeout_seconds=0.35, max_stored=15)
        self.assertTrue(coordinator.wait(timeout=10.0))
        self.assertEqual(coordinator.get_status()["status"], "TIMEOUT")

        lock_path = os.path.join(self.work_directory, "lock.dat")
        first_lock = InstanceLock(lock_path)
        second_lock = InstanceLock(lock_path)
        self.assertTrue(first_lock.acquire())
        self.assertFalse(second_lock.acquire())
        self.assertEqual(run_application([], lock_path, FakeTerminal([]).read, FakeTerminal([]).write), 1)
        first_lock.release()

        terminal = FakeTerminal(["abc", "5", "bad", "LIMIT"])
        self.assertEqual(read_integer("Číslo", 1, 10, terminal.read, terminal.write), 5)
        self.assertEqual(read_choice("Režim", ("UNLIMITED", "LIMIT"), terminal.read, terminal.write), "LIMIT")

        app_terminal = FakeTerminal(["2", "1", "2", "10", "0"])
        code = run_application(["--unlock", "--config", os.path.join("config", "vo1_simple.json")], lock_path, app_terminal.read, app_terminal.write)
        self.assertEqual(code, 0)
        self.assertIn("čistě ukončena", "\n".join(app_terminal.outputs))


if __name__ == "__main__":
    unittest.main()
