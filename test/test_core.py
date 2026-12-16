"""Unit testy doménového modelu, rozhraní pravidel, kombinací a scénářů VO1 až R5X."""

import os
import unittest

from src.model import Doctor, HospitalScenario, SHIFT_DAY, SHIFT_NIGHT, Schedule, ShiftSlot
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
    SCOPE_PER_WEEK,
    SCOPE_TOTAL,
    SchedulingRuleInterface,
    ShiftCountLimitRule,
)
from src.solver import SequentialSolver, generate_combinations
from src.storage import load_scenario


class TestModelRulesAndSolver(unittest.TestCase):
    """Ověřuje doménový model, rozhraní, všech 6 pravidel, kombinace a scénáře VO1-R5X."""

    def test_model_validation_hashing_and_formatting(self):
        """Ověří zapouzdření třídy Doctor, validace ShiftSlot, scénář a formátování rozpisu."""
        doctor = Doctor("  Gabriela ", ["Chirurgie"], "night")
        self.assertEqual(doctor.name, "Gabriela")
        self.assertTrue(doctor.has_qualification("chirurgie"))
        self.assertTrue(doctor.prefers_shift(SHIFT_NIGHT))
        self.assertEqual(len({doctor, Doctor("Gabriela"), Doctor("Adam")}), 2)

        for invalid_call in (
            lambda: Doctor(""),
            lambda: Doctor("Adam", [], "EVENING"),
            lambda: ShiftSlot(0, 0, 7, SHIFT_DAY, 1),
            lambda: ShiftSlot(0, 0, 0, SHIFT_DAY, 1, {"chirurgie": 2}),
            lambda: HospitalScenario("Test", 2, [Doctor("Adam"), Doctor("Adam")]),
        ):
            with self.assertRaises(ValueError):
                invalid_call()

        scenario = HospitalScenario("Interna", 1, [doctor, Doctor("Adam")], weekday_day_doctors=2)
        first = Schedule([(0, 1), (1,)])
        reordered = Schedule([(1, 0), (1,)])
        self.assertEqual(first, reordered)
        self.assertEqual(len({first, reordered}), 1)
        self.assertIn("Gabriela [chirurgie]", first.format_for_doctors(scenario))
        self.assertEqual(len(first.to_dictionary(scenario)["days"]), 1)

    def test_interface_rules_and_factory(self):
        """Ověří NotImplementedError na SchedulingRuleInterface, všech 6 pravidel i RuleFactory."""
        doctors = [Doctor("Adam", ["chirurgie"]), Doctor("Barbora"), Doctor("Cyril"), Doctor("David")]
        scenario = HospitalScenario("Oddělení", 4, doctors, 0, 2, 2, 2, 2)

        interface = SchedulingRuleInterface()
        for call in (
            lambda: interface.is_doctor_allowed_on_slot(0, scenario.shift_slots[0], scenario),
            lambda: interface.is_partial_valid([(0, 1)], 0, scenario),
            lambda: interface.is_complete_valid([(0, 1)], scenario),
            lambda: interface.describe(),
        ):
            with self.assertRaises(NotImplementedError):
                call()

        self.assertFalse(MaxOneShiftPerDayRule().is_partial_valid([(0, 1), (1, 2)], 1, scenario))
        self.assertFalse(RestAfterNightShiftRule().is_partial_valid([(0, 1), (2, 3), (2, 0)], 2, scenario))
        self.assertFalse(MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Cyril").is_partial_valid([(0, 1), (2, 3), (0, 1), (2, 3)], 3, scenario))
        self.assertFalse(MaxConsecutiveRule(2, CONSECUTIVE_WORKING_DAYS, "Adam").is_partial_valid([(0, 1), (2, 3), (0, 1), (2, 3), (0, 1)], 4, scenario))
        self.assertFalse(DoctorAvailabilityRule("Barbora", forbidden_weekdays=[0], exception_days=[7]).is_doctor_allowed_on_slot(1, scenario.shift_slots[0], scenario))
        self.assertFalse(ShiftCountLimitRule("Adam", SCOPE_TOTAL, max_shifts=1).is_partial_valid([(0, 1), (2, 3), (0, 1)], 2, scenario))
        self.assertFalse(DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Adam", ["Barbora"]).is_partial_valid([(0, 1)], 0, scenario))
        self.assertFalse(DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam"]).is_partial_valid([(2, 3)], 0, scenario))
        self.assertTrue(len(RuleFactory.create_rule({"type": "MAX_ONE_SHIFT_PER_DAY"}).describe()) > 5)
        with self.assertRaises(ValueError):
            RuleFactory.create_rule({"type": "UNKNOWN"})

    def test_combinations_all_five_scenarios_and_conflicts(self):
        """Ověří yield generátor kombinací, všech 5 JSON scénářů VO1-R5X a detekci konfliktů."""
        pairs = list(generate_combinations(["A", "B", "C", "D"], 2))
        self.assertEqual(len(pairs), 6)
        self.assertEqual(len(set(pairs)), 6)
        self.assertEqual(list(generate_combinations(["A"], 0)), [()])
        with self.assertRaises(ValueError):
            list(generate_combinations(["A"], -1))

        for filename, limit_count, expected_count in (
            ("vo1_simple.json", None, 4),
            ("vt2_availability.json", 30, 30),
            ("vu3_qualifications.json", 10, 10),
            ("o4v_four_weeks.json", 1, 1),
            ("r5x_shortage.json", None, 0),
        ):
            scenario = load_scenario(os.path.join("config", filename))
            schedules, found_count, unused_nodes = SequentialSolver(scenario).solve(limit_count=limit_count)
            self.assertEqual(found_count, expected_count)
            self.assertEqual(len(schedules), len(set(schedules)))
            for schedule in schedules:
                self.assertTrue(all(rule.is_complete_valid(list(schedule.assignments), scenario) for rule in scenario.rules))

        conflict = HospitalScenario(
            "Konflikt", 7, [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")],
            rules=[
                MaxOneShiftPerDayRule(),
                DoctorAvailabilityRule("Adam", forbidden_days=[0, 1, 2, 3, 4, 5]),
                ShiftCountLimitRule("Adam", SCOPE_PER_WEEK, min_shifts=3),
            ],
        )
        feasible, reason = SequentialSolver(conflict).check_feasibility()
        self.assertFalse(feasible)
        self.assertIn("Konflikt pravidel", reason)


if __name__ == "__main__":
    unittest.main()
