"""Automatizované unit a integrační testy celé aplikace (model, pravidla, solver, multiprocessing, I/O)."""

import os
import shutil
import time
import unittest

from src.main import read_choice, read_integer, run_application
from src.model import Doctor, HospitalScenario, SHIFT_DAY, SHIFT_NIGHT, Schedule, ShiftSlot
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
from src.rules import (
    CONSECUTIVE_NIGHT_SHIFTS,
    CONSECUTIVE_WORKING_DAYS,
    DoctorAvailabilityRule,
    DoctorPairRule,
    MaxConsecutiveRule,
    MaxOneShiftPerDayRule,
    PAIR_FORBIDDEN_TOGETHER,
    PAIR_REQUIRES_PARTNER,
    RestAfterNightShiftRule,
    RuleFactory,
    SCOPE_TOTAL,
    SchedulingRuleInterface,
    ShiftCountLimitRule,
)
from src.solver import SequentialSolver, generate_combinations
from src.storage import InstanceLock, export_schedules_text, load_scenario


class TestHospitalScheduler(unittest.TestCase):
    """Ověřuje všechny klíčové části aplikace včetně 5 scénářů VO1-R5X a paralelního enginu."""

    def setUp(self):
        """Vytvoří dočasný pracovní adresář pro testovací logy a výstupy."""
        self.work_directory = os.path.join("output", "test_temp")
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)
        if not os.path.isdir("output"):
            os.mkdir("output")
        os.mkdir(self.work_directory)

    def tearDown(self):
        """Odstraní dočasný pracovní adresář."""
        if os.path.isdir(self.work_directory):
            shutil.rmtree(self.work_directory)

    def test_model_rules_and_combinations(self):
        """Ověří model, rozhraní SchedulingRuleInterface, všech 6 pravidel, RuleFactory a kombinace."""
        surgeon = Doctor("  Gabriela ", ["Chirurgie"], "night")
        self.assertEqual(surgeon.name, "Gabriela")
        self.assertTrue(surgeon.has_qualification("chirurgie"))
        self.assertEqual(len({surgeon, Doctor("Gabriela"), Doctor("Adam")}), 2)
        with self.assertRaises(ValueError):
            Doctor("")
        with self.assertRaises(ValueError):
            ShiftSlot(0, 0, 7, SHIFT_DAY, 1)

        doctors = [Doctor("Adam", ["chirurgie"]), Doctor("Barbora"), Doctor("Cyril"), Doctor("David")]
        scenario = HospitalScenario("Oddělení", 4, doctors, 0, 2, 2, 2, 2)
        schedule = Schedule([(0, 1), (2, 3), (0, 1), (2, 3), (0, 1), (2, 3), (0, 1), (2, 3)])
        self.assertEqual(schedule, Schedule([(1, 0), (3, 2), (0, 1), (2, 3), (0, 1), (2, 3), (0, 1), (2, 3)]))
        self.assertIn("Adam [chirurgie]", schedule.format_for_doctors(scenario))

        interface = SchedulingRuleInterface()
        with self.assertRaises(NotImplementedError):
            interface.is_doctor_allowed_on_slot(0, scenario.shift_slots[0], scenario)
        with self.assertRaises(NotImplementedError):
            interface.is_partial_valid([(0, 1)], 0, scenario)
        with self.assertRaises(NotImplementedError):
            interface.is_complete_valid([(0, 1)], scenario)

        self.assertFalse(MaxOneShiftPerDayRule().is_partial_valid([(0, 1), (1, 2)], 1, scenario))
        self.assertFalse(RestAfterNightShiftRule().is_partial_valid([(0, 1), (2, 3), (2, 0)], 2, scenario))
        self.assertFalse(MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Cyril").is_partial_valid([(0, 1), (2, 3), (0, 1), (2, 3)], 3, scenario))
        self.assertFalse(MaxConsecutiveRule(2, CONSECUTIVE_WORKING_DAYS, "Adam").is_partial_valid([(0, 1), (2, 3), (0, 1), (2, 3), (0, 1)], 4, scenario))
        self.assertFalse(DoctorAvailabilityRule("Barbora", forbidden_weekdays=[0]).is_doctor_allowed_on_slot(1, scenario.shift_slots[0], scenario))
        self.assertFalse(ShiftCountLimitRule("Adam", SCOPE_TOTAL, max_shifts=1).is_partial_valid([(0, 1), (2, 3), (0, 1)], 2, scenario))
        self.assertFalse(DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Adam", ["Barbora"]).is_partial_valid([(0, 1)], 0, scenario))
        self.assertFalse(DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam"]).is_partial_valid([(2, 3)], 0, scenario))
        with self.assertRaises(ValueError):
            RuleFactory.create_rule({"type": "UNKNOWN"})

        self.assertEqual(len(list(generate_combinations(["A", "B", "C", "D"], 2))), 6)
        with self.assertRaises(ValueError):
            list(generate_combinations(["A"], -1))

    def test_all_five_moodle_scenarios(self):
        """Ověří načtení a správné vyřešení všech 5 vzorových JSON scénářů VO1 až R5X."""
        for filename, limit_count, expected_count in (
            ("vo1_simple.json", None, 4),
            ("vt2_availability.json", 30, 30),
            ("vu3_qualifications.json", 10, 10),
            ("o4v_four_weeks.json", 1, 1),
            ("r5x_shortage.json", None, 0),
        ):
            scenario = load_scenario(os.path.join("config", filename))
            schedules, found_count = SequentialSolver(scenario).solve(limit_count=limit_count)
            self.assertEqual(found_count, expected_count)
            self.assertEqual(len(schedules), len(set(schedules)))
            for schedule in schedules:
                self.assertTrue(all(rule.is_complete_valid(list(schedule.assignments), scenario) for rule in scenario.rules))

    def test_parallel_modes_and_controls(self):
        """Ověří paralelní UNLIMITED bez duplicit, LIMIT, PAUSE/RESUME, STOP, TIMEOUT, INFEASIBLE a log."""
        medium = HospitalScenario(
            "Paralelní", 3, [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David")],
            rules=[MaxOneShiftPerDayRule(), RestAfterNightShiftRule(), DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT)],
        )
        sequential_schedules, sequential_count = SequentialSolver(medium).solve(max_stored=5000)

        coordinator = ParallelCoordinator(self.work_directory)
        coordinator.configure(medium, worker_count=3, mode=MODE_UNLIMITED, max_stored=5000)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))
        self.assertEqual(coordinator.get_status()["status"], STATUS_COMPLETED)
        self.assertEqual(coordinator.get_status()["found"], sequential_count)
        self.assertEqual(set(coordinator.get_collected_schedules()), set(sequential_schedules))
        self.assertGreaterEqual(len(coordinator.activity_logger.read_recent_lines(50)), 4)

        coordinator.configure(medium, worker_count=3, mode=MODE_LIMIT, limit_count=7)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=15.0))
        self.assertEqual(coordinator.get_status()["found"], 7)

        large = HospitalScenario(
            "Velký", 7, [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva", "Filip")],
            0, 2, 2, 2, 2, rules=[MaxOneShiftPerDayRule()],
        )
        coordinator.configure(large, worker_count=2, mode=MODE_UNLIMITED, max_stored=20)
        coordinator.start()
        time.sleep(0.2)
        self.assertTrue(coordinator.pause())
        self.assertEqual(coordinator.get_status()["status"], STATUS_PAUSED)
        self.assertTrue(coordinator.resume())
        self.assertTrue(coordinator.stop())
        self.assertEqual(coordinator.get_status()["status"], STATUS_STOPPED)

        coordinator.configure(large, worker_count=2, mode=MODE_TIMEOUT, timeout_seconds=0.35, max_stored=15)
        coordinator.start()
        self.assertTrue(coordinator.wait_until_finished(timeout=10.0))
        self.assertEqual(coordinator.get_status()["status"], STATUS_TIMEOUT)

        coordinator.configure(HospitalScenario("Málo", 2, [Doctor("Adam")], rules=[MaxOneShiftPerDayRule()]), worker_count=2)
        coordinator.start()
        self.assertEqual(coordinator.get_status()["status"], STATUS_INFEASIBLE)

    def test_lock_export_and_application(self):
        """Ověří binární lock.dat, export TXT, validaci vstupů i spuštění aplikace."""
        lock_path = os.path.join(self.work_directory, "lock.dat")
        first_lock = InstanceLock(lock_path)
        second_lock = InstanceLock(lock_path)
        self.assertTrue(first_lock.acquire())
        self.assertFalse(second_lock.acquire())
        self.assertEqual(run_application([], lock_path, output_function=lambda unused_text: None), 1)
        first_lock.release()
        self.assertTrue(second_lock.acquire(force_unlock=True))
        second_lock.release()

        vo1 = load_scenario(os.path.join("config", "vo1_simple.json"))
        schedules, unused_count = SequentialSolver(vo1).solve()
        txt_path = os.path.join(self.work_directory, "rozpis.txt")
        export_schedules_text(schedules, vo1, txt_path)
        self.assertTrue(os.path.isfile(txt_path))

        entries = iter(["abc", "5", "bad", "LIMIT"])
        self.assertEqual(read_integer("Číslo", 1, 10, lambda unused_prompt: next(entries), lambda unused_text: None), 5)
        self.assertEqual(read_choice("Režim", ("UNLIMITED", "LIMIT"), lambda unused_prompt: next(entries), lambda unused_text: None), "LIMIT")

        commands = iter(["2", "1", "2", "10", "0"])
        outputs = []
        code = run_application(
            ["--unlock", "--config", os.path.join("config", "vo1_simple.json")],
            lock_path,
            lambda unused_prompt: next(commands),
            lambda text: outputs.append(text),
        )
        self.assertEqual(code, 0)
        self.assertIn("čistě ukončena", "\n".join(outputs))


if __name__ == "__main__":
    unittest.main()
