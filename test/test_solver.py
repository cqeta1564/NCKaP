"""Unit testy generátoru kombinací a sekvenčního řešiče na všech 5 vzorových situacích VO1 až R5X."""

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
    """Ověřuje generátor kombinací, úplnost prohledávání a všech 5 referenčních scénářů ze zadání."""

    def test_generate_combinations_completeness_and_edge_cases(self):
        """Ověří bezduplicitní generování kombinací a hraniční vstupy."""
        pairs = list(generate_combinations(["A", "B", "C", "D"], 2))
        self.assertEqual(len(pairs), 6)
        self.assertEqual(len(set(pairs)), 6)
        self.assertEqual(list(generate_combinations(["A", "B"], 0)), [()])
        self.assertEqual(list(generate_combinations(["A", "B"], 3)), [])
        with self.assertRaises(ValueError):
            list(generate_combinations(["A"], -1))

    def test_scenario_vo1_simple_planning_completeness(self):
        """VO1: 2 lékaři, 2 dny (Po-Út), 1 na denní, 1 na noční -> přesně 4 unikátní rozpisy."""
        scenario = HospitalScenario(
            hospital_name="VO1 Oddělení",
            total_days=2,
            doctors=[Doctor("Adam"), Doctor("Barbora")],
            start_weekday=0,
            weekday_day_doctors=1,
            weekday_night_doctors=1,
            rules=[MaxOneShiftPerDayRule()],
        )
        solver = SequentialSolver(scenario)
        schedules, found_count, unused_nodes = solver.solve()
        self.assertEqual(found_count, 4)
        self.assertEqual(len(set(schedules)), 4)

    def test_scenario_vt2_individual_availability(self):
        """VT2: 5 lékařů, celý týden, individuální dostupnost, min/max směn a odpočinek po noční."""
        doctors = [
            Doctor("Adam"),
            Doctor("Barbora"),
            Doctor("Cyril"),
            Doctor("David"),
            Doctor("Eva"),
        ]
        rules = [
            MaxOneShiftPerDayRule(),
            RestAfterNightShiftRule(),
            DoctorAvailabilityRule("Adam", forbidden_weekdays=[0, 2]),
            DoctorAvailabilityRule("Barbora", forbidden_weekdays=[5, 6]),
            DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_NIGHT),
            ShiftCountLimitRule("David", scope=SCOPE_PER_WEEK, min_shifts=2),
            ShiftCountLimitRule("Eva", scope=SCOPE_PER_WEEK, max_shifts=3),
        ]
        scenario = HospitalScenario(
            hospital_name="VT2 Oddělení",
            total_days=7,
            doctors=doctors,
            start_weekday=0,
            rules=rules,
        )
        solver = SequentialSolver(scenario)
        schedules, found_count, unused_nodes = solver.solve(limit_count=50)
        self.assertEqual(found_count, 50)
        self.assertEqual(len(schedules), len(set(schedules)))

        for schedule in schedules:
            for rule in rules:
                self.assertTrue(rule.is_complete_valid(list(schedule.assignments), scenario))

    def test_scenario_vu3_qualifications_and_relationships_limit_10(self):
        """VU3: 8 lékařů, chirurgická atestace, dohled, zákaz dvojice a LIMIT 10."""
        doctors = [
            Doctor("Adam", ["chirurgie"]),
            Doctor("Barbora", ["chirurgie"]),
            Doctor("Cyril", ["chirurgie"]),
            Doctor("David"),
            Doctor("Eva"),
            Doctor("Filip"),
            Doctor("Gabriela", ["chirurgie", "intenzivni_medicina"]),
            Doctor("Hana", ["anesteziologie"]),
        ]
        rules = [
            MaxOneShiftPerDayRule(),
            DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam", "Gabriela"]),
            DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Barbora", ["Cyril"]),
            DoctorAvailabilityRule("Eva", forbidden_weekdays=[1, 3]),
            DoctorAvailabilityRule("Filip", forbidden_weekdays=[5, 6]),
            MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Gabriela"),
            DoctorAvailabilityRule("Hana", allowed_shift_type=SHIFT_DAY),
        ]
        scenario = HospitalScenario(
            hospital_name="VU3 Chirurgie",
            total_days=7,
            doctors=doctors,
            start_weekday=0,
            weekday_day_doctors=2,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
            day_qualifications={"chirurgie": 1},
            night_qualifications={"chirurgie": 1},
            rules=rules,
        )
        solver = SequentialSolver(scenario)
        schedules, found_count, unused_nodes = solver.solve(limit_count=10)
        self.assertEqual(found_count, 10)
        self.assertEqual(len(set(schedules)), 10)

        for schedule in schedules:
            for rule in rules:
                self.assertTrue(rule.is_complete_valid(list(schedule.assignments), scenario))

    def test_scenario_o4v_four_weeks_changes_and_preferences(self):
        """O4V: 10 lékařů, 28 dnů (4 týdny), dovolená, výjimka poslední pondělí, preference, LIMIT 1."""
        doctors = [
            Doctor("Adam"),
            Doctor("Barbora"),
            Doctor("Cyril"),
            Doctor("David"),
            Doctor("Eva"),
            Doctor("Filip"),
            Doctor("Gabriela"),
            Doctor("Hana"),
            Doctor("Ivan", [], SHIFT_NIGHT),
            Doctor("Jana", [], SHIFT_DAY),
        ]
        rules = [
            MaxOneShiftPerDayRule(),
            DoctorAvailabilityRule("Adam", forbidden_days=list(range(7, 14))),
            DoctorAvailabilityRule("Barbora", forbidden_weekdays=[0], exception_days=[21]),
            DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_DAY, from_day=0, to_day=13),
            ShiftCountLimitRule("David", scope=SCOPE_TOTAL, max_shifts=8),
            DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Eva", ["Filip"], active_weekdays=[0, 1, 2, 3, 4]),
            MaxConsecutiveRule(3, CONSECUTIVE_WORKING_DAYS, "Gabriela"),
            ShiftCountLimitRule("Hana", scope=SCOPE_PER_WEEK, shift_type=SHIFT_DAY, min_shifts=1),
        ]
        scenario = HospitalScenario(
            hospital_name="O4V Nemocnice",
            total_days=28,
            doctors=doctors,
            start_weekday=0,
            weekday_day_doctors=3,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
            rules=rules,
        )
        solver = SequentialSolver(scenario)
        schedules, found_count, unused_nodes = solver.solve(limit_count=1)
        self.assertEqual(found_count, 1)
        for rule in rules:
            self.assertTrue(rule.is_complete_valid(list(schedules[0].assignments), scenario))

    def test_scenario_r5x_staff_shortage_detected_immediately(self):
        """R5X: 6 lékařů, 2 na denní + 2 na noční, v pátek 4 chybí -> neřešitelné (0 rozpisů)."""
        doctors = [
            Doctor("Adam"),
            Doctor("Barbora"),
            Doctor("Cyril"),
            Doctor("David"),
            Doctor("Eva"),
            Doctor("Filip"),
        ]
        rules = [
            MaxOneShiftPerDayRule(),
            DoctorAvailabilityRule("Adam", forbidden_days=[4]),
            DoctorAvailabilityRule("Barbora", forbidden_days=[4]),
            DoctorAvailabilityRule("Cyril", forbidden_days=[4]),
            DoctorAvailabilityRule("David", forbidden_days=[4]),
        ]
        scenario = HospitalScenario(
            hospital_name="R5X Oddělení",
            total_days=7,
            doctors=doctors,
            start_weekday=0,
            weekday_day_doctors=2,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
            rules=rules,
        )
        solver = SequentialSolver(scenario)
        is_feasible, reason = solver.check_feasibility()
        self.assertFalse(is_feasible)
        self.assertIn("Den 5", reason)

        schedules, found_count, visited_nodes = solver.solve()
        self.assertEqual(found_count, 0)
        self.assertEqual(len(schedules), 0)
        self.assertEqual(visited_nodes, 0)

    def test_contradictory_rules_and_ethical_warnings(self):
        """Ověří detekci protichůdných pravidel (dovolená vs minimum směn) a etických upozornění."""
        contradictory = HospitalScenario(
            hospital_name="Konfliktní oddělení",
            total_days=7,
            doctors=[Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")],
            rules=[
                MaxOneShiftPerDayRule(),
                DoctorAvailabilityRule("Adam", forbidden_days=[0, 1, 2, 3, 4, 5]),
                ShiftCountLimitRule("Adam", scope=SCOPE_PER_WEEK, min_shifts=3),
            ],
        )
        solver = SequentialSolver(contradictory)
        feasible, reason = solver.check_feasibility()
        self.assertFalse(feasible)
        self.assertIn("Konflikt pravidel pro lékaře Adam", reason)

        unethical_scenario = HospitalScenario(
            hospital_name="Bez ochranných pravidel",
            total_days=7,
            doctors=[Doctor("Adam"), Doctor("Barbora")],
            rules=[],
        )
        warnings = SequentialSolver(unethical_scenario).check_ethical_warnings()
        self.assertEqual(len(warnings), 3)

        ethical_scenario = HospitalScenario(
            hospital_name="Eticky ošetřené oddělení",
            total_days=7,
            doctors=[Doctor("Adam"), Doctor("Barbora"), Doctor("Cyril")],
            rules=[
                MaxOneShiftPerDayRule(),
                RestAfterNightShiftRule(),
                MaxConsecutiveRule(5, CONSECUTIVE_WORKING_DAYS),
            ],
        )
        self.assertEqual(SequentialSolver(ethical_scenario).check_ethical_warnings(), [])


if __name__ == "__main__":
    unittest.main()
