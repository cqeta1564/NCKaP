"""Unit testy generátoru kombinací a sekvenčního řešiče na všech 5 vzorových scénářích VO1 až R5X."""

import unittest

from src.engine.combinations import generate_combinations
from src.engine.sequential_solver import SequentialSolver
from src.model.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.rules.rules import (
    CONSECUTIVE_NIGHT_SHIFTS,
    CONSECUTIVE_WORKING_DAYS,
    DoctorAvailabilityRule,
    DoctorPairRule,
    MaxConsecutiveRule,
    MaxOneShiftPerDayRule,
    PAIR_FORBIDDEN_TOGETHER,
    PAIR_REQUIRES_PARTNER,
    RestAfterNightShiftRule,
    SCOPE_PER_WEEK,
    SCOPE_TOTAL,
    ShiftCountLimitRule,
)


class TestSolver(unittest.TestCase):
    """Ověřuje generátor kombinací, úplnost prohledávání, všech 5 referenčních scénářů i konflikty."""

    def test_generate_combinations_and_vo1(self):
        """Ověří generátor kombinací a úplnost scénáře VO1 (přesně 4 unikátní rozpisy)."""
        pairs = list(generate_combinations(["A", "B", "C", "D"], 2))
        self.assertEqual(len(pairs), 6)
        self.assertEqual(len(set(pairs)), 6)
        self.assertEqual(list(generate_combinations(["A", "B"], 0)), [()])
        self.assertEqual(list(generate_combinations(["A", "B"], 3)), [])
        with self.assertRaises(ValueError):
            list(generate_combinations(["A"], -1))

        vo1 = HospitalScenario("VO1", 2, [Doctor("Adam"), Doctor("Barbora")], rules=[MaxOneShiftPerDayRule()])
        schedules, found_count, unused_nodes = SequentialSolver(vo1).solve()
        self.assertEqual(found_count, 4)
        self.assertEqual(len(set(schedules)), 4)

    def test_vt2_vu3_and_o4v_reference_scenarios(self):
        """Ověří správnost nalezených rozpisů pro vzorové situace VT2, VU3 (LIMIT 10) a O4V (28 dnů)."""
        vt2_rules = [
            MaxOneShiftPerDayRule(),
            RestAfterNightShiftRule(),
            DoctorAvailabilityRule("Adam", forbidden_weekdays=[0, 2]),
            DoctorAvailabilityRule("Barbora", forbidden_weekdays=[5, 6]),
            DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT),
            ShiftCountLimitRule("David", SCOPE_PER_WEEK, min_shifts=2),
            ShiftCountLimitRule("Eva", SCOPE_PER_WEEK, max_shifts=3),
        ]
        vt2 = HospitalScenario("VT2", 7, [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva")], rules=vt2_rules)
        vt2_schedules, vt2_count, unused_nodes = SequentialSolver(vt2).solve(limit_count=50)
        self.assertEqual(vt2_count, 50)
        self.assertEqual(len(set(vt2_schedules)), 50)
        for schedule in vt2_schedules:
            self.assertTrue(all(rule.is_complete_valid(list(schedule.assignments), vt2) for rule in vt2_rules))

        vu3_doctors = [
            Doctor("Adam", ["chirurgie"]), Doctor("Barbora", ["chirurgie"]), Doctor("Cyril", ["chirurgie"]),
            Doctor("David"), Doctor("Eva"), Doctor("Filip"),
            Doctor("Gabriela", ["chirurgie", "intenzivni_medicina"]), Doctor("Hana", ["anesteziologie"]),
        ]
        vu3_rules = [
            MaxOneShiftPerDayRule(),
            DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam", "Gabriela"]),
            DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Barbora", ["Cyril"]),
            DoctorAvailabilityRule("Eva", forbidden_weekdays=[1, 3]),
            DoctorAvailabilityRule("Filip", forbidden_weekdays=[5, 6]),
            MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Gabriela"),
            DoctorAvailabilityRule("Hana", allowed_shift_type=SHIFT_DAY),
        ]
        vu3 = HospitalScenario("VU3", 7, vu3_doctors, 0, 2, 2, 2, 2, {"chirurgie": 1}, {"chirurgie": 1}, rules=vu3_rules)
        vu3_schedules, vu3_count, unused_nodes = SequentialSolver(vu3).solve(limit_count=10)
        self.assertEqual(vu3_count, 10)
        self.assertEqual(len(set(vu3_schedules)), 10)
        for schedule in vu3_schedules:
            self.assertTrue(all(rule.is_complete_valid(list(schedule.assignments), vu3) for rule in vu3_rules))

        o4v_doctors = [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva", "Filip", "Gabriela", "Hana")]
        o4v_doctors.extend([Doctor("Ivan", [], SHIFT_NIGHT), Doctor("Jana", [], SHIFT_DAY)])
        o4v_rules = [
            MaxOneShiftPerDayRule(),
            DoctorAvailabilityRule("Adam", forbidden_days=list(range(7, 14))),
            DoctorAvailabilityRule("Barbora", forbidden_weekdays=[0], exception_days=[21]),
            DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_DAY, from_day=0, to_day=13),
            ShiftCountLimitRule("David", SCOPE_TOTAL, max_shifts=8),
            DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Eva", ["Filip"], [0, 1, 2, 3, 4]),
            MaxConsecutiveRule(3, CONSECUTIVE_WORKING_DAYS, "Gabriela"),
            ShiftCountLimitRule("Hana", SCOPE_PER_WEEK, SHIFT_DAY, min_shifts=1),
        ]
        o4v = HospitalScenario("O4V", 28, o4v_doctors, 0, 3, 2, 2, 2, rules=o4v_rules)
        o4v_schedules, o4v_count, unused_nodes = SequentialSolver(o4v).solve(limit_count=1)
        self.assertEqual(o4v_count, 1)
        self.assertTrue(all(rule.is_complete_valid(list(o4v_schedules[0].assignments), o4v) for rule in o4v_rules))

    def test_r5x_infeasibility_conflicts_and_ethical_warnings(self):
        """Ověří okamžitou detekci R5X, konfliktních minim směn i etická upozornění."""
        r5x_doctors = [Doctor(name) for name in ("Adam", "Barbora", "Cyril", "David", "Eva", "Filip")]
        r5x_rules = [MaxOneShiftPerDayRule()] + [DoctorAvailabilityRule(name, forbidden_days=[4]) for name in ("Adam", "Barbora", "Cyril", "David")]
        r5x_solver = SequentialSolver(HospitalScenario("R5X", 7, r5x_doctors, 0, 2, 2, 2, 2, rules=r5x_rules))
        feasible, reason = r5x_solver.check_feasibility()
        self.assertFalse(feasible)
        self.assertIn("Den 5", reason)
        self.assertEqual(r5x_solver.solve(), ([], 0, 0))

        conflict_scenario = HospitalScenario(
            "Konflikt", 7, [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")],
            rules=[
                MaxOneShiftPerDayRule(),
                DoctorAvailabilityRule("Adam", forbidden_days=[0, 1, 2, 3, 4, 5]),
                ShiftCountLimitRule("Adam", SCOPE_PER_WEEK, min_shifts=3),
            ],
        )
        conflict_ok, conflict_reason = SequentialSolver(conflict_scenario).check_feasibility()
        self.assertFalse(conflict_ok)
        self.assertIn("Konflikt pravidel pro lékaře Adam", conflict_reason)

        unethical = HospitalScenario("Bez pravidel", 7, [Doctor("Adam"), Doctor("Barbora")], rules=[])
        self.assertEqual(len(SequentialSolver(unethical).check_ethical_warnings()), 3)
        ethical = HospitalScenario(
            "Etické", 7, [Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")],
            rules=[MaxOneShiftPerDayRule(), RestAfterNightShiftRule(), MaxConsecutiveRule(5, CONSECUTIVE_WORKING_DAYS)],
        )
        self.assertEqual(SequentialSolver(ethical).check_ethical_warnings(), [])


if __name__ == "__main__":
    unittest.main()
