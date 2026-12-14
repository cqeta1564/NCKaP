"""Unit testy rozhraní SchedulingRuleInterface, všech 6 pravidel a továrny RuleFactory."""

import unittest

from src.model.doctor import Doctor, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.rules.rule_factory import RuleFactory
from src.rules.rule_interface import SchedulingRuleInterface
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


class TestRules(unittest.TestCase):
    """Ověřuje všechna plánovací pravidla, ořezávání větví, továrnu i chybové stavy."""

    def setUp(self):
        """Připraví základní 4denní scénář se čtyřmi lékaři pro testování pravidel."""
        self.doctors = [
            Doctor("Adam", ["chirurgie"]),
            Doctor("Barbora", ["chirurgie"]),
            Doctor("Cyril"),
            Doctor("David"),
        ]
        self.scenario = HospitalScenario(
            hospital_name="Testovací oddělení",
            total_days=4,
            doctors=self.doctors,
            start_weekday=0,
            weekday_day_doctors=1,
            weekday_night_doctors=1,
        )

    def test_interface_methods_raise_not_implemented_error(self):
        """Ověří, že přímé volání metod na SchedulingRuleInterface vyhodí NotImplementedError."""
        interface_instance = SchedulingRuleInterface()
        slot = self.scenario.get_slot(0)
        with self.assertRaises(NotImplementedError):
            interface_instance.is_doctor_allowed_on_slot(0, slot, self.scenario)
        with self.assertRaises(NotImplementedError):
            interface_instance.is_partial_valid([(0,)], 0, self.scenario)
        with self.assertRaises(NotImplementedError):
            interface_instance.is_complete_valid([(0,)], self.scenario)
        with self.assertRaises(NotImplementedError):
            interface_instance.to_dictionary()
        with self.assertRaises(NotImplementedError):
            interface_instance.describe()

    def test_max_one_shift_per_day_rule(self):
        """Ověří zákaz denní i noční směny téhož lékaře v jednom dni."""
        rule = MaxOneShiftPerDayRule()
        self.assertFalse(rule.is_partial_valid([(0,), (0,)], 1, self.scenario))
        self.assertTrue(rule.is_partial_valid([(0,), (1,)], 1, self.scenario))

    def test_rest_after_night_shift_rule(self):
        """Ověří zákaz ranní směny bezprostředně po odsloužené noční směně."""
        rule = RestAfterNightShiftRule()
        invalid_partial = [(0,), (1,), (1,)]
        valid_partial = [(0,), (1,), (2,)]
        self.assertFalse(rule.is_partial_valid(invalid_partial, 2, self.scenario))
        self.assertTrue(rule.is_partial_valid(valid_partial, 2, self.scenario))

    def test_max_consecutive_nights_and_working_days(self):
        """Ověří omezení po sobě jdoucích nočních směn i pracovních dnů v řadě."""
        night_rule = MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Cyril")
        two_nights = [(0,), (2,), (1,), (2,)]
        self.assertFalse(night_rule.is_partial_valid(two_nights, 3, self.scenario))

        days_rule = MaxConsecutiveRule(2, CONSECUTIVE_WORKING_DAYS, "Adam")
        three_days = [(0,), (1,), (2,), (0,), (0,)]
        self.assertFalse(days_rule.is_partial_valid(three_days, 4, self.scenario))

    def test_doctor_availability_with_weekday_exception_and_date_window(self):
        """Ověří zakázané dny v týdnu s výjimkou i časově omezený povolený typ směny."""
        monday_rule = DoctorAvailabilityRule(
            doctor_name="Barbora",
            forbidden_weekdays=[0],
            exception_days=[7],
        )
        two_week_scenario = HospitalScenario(
            hospital_name="Měsíční oddělení",
            total_days=8,
            doctors=self.doctors,
            start_weekday=0,
        )
        first_monday_slot = two_week_scenario.get_slot(0)
        second_monday_slot = two_week_scenario.get_slot(14)
        self.assertFalse(monday_rule.is_doctor_allowed_on_slot(1, first_monday_slot, two_week_scenario))
        self.assertTrue(monday_rule.is_doctor_allowed_on_slot(1, second_monday_slot, two_week_scenario))

        window_shift_rule = DoctorAvailabilityRule(
            doctor_name="Cyril",
            allowed_shift_type=SHIFT_DAY,
            from_day=0,
            to_day=1,
        )
        self.assertFalse(window_shift_rule.is_doctor_allowed_on_slot(2, self.scenario.get_slot(1), self.scenario))
        self.assertTrue(window_shift_rule.is_doctor_allowed_on_slot(2, self.scenario.get_slot(5), self.scenario))

    def test_shift_count_limit_early_pruning_for_min_and_max(self):
        """Ověří okamžité oříznutí při překročení maxima i nedosažitelnosti minima."""
        max_rule = ShiftCountLimitRule(doctor_name="Adam", scope=SCOPE_TOTAL, max_shifts=1)
        exceeded = [(0,), (1,), (0,)]
        self.assertFalse(max_rule.is_partial_valid(exceeded, 2, self.scenario))

        min_day_rule = ShiftCountLimitRule(
            doctor_name="David",
            scope=SCOPE_PER_WEEK,
            shift_type=SHIFT_DAY,
            min_shifts=2,
        )
        too_late_for_two_days = [(0,), (1,), (0,), (1,), (0,), (1,)]
        self.assertFalse(min_day_rule.is_partial_valid(too_late_for_two_days, 5, self.scenario))

    def test_doctor_pair_forbidden_and_requires_partner(self):
        """Ověří zákaz společné služby ve všední dny a povinný dohled školitele."""
        pair_scenario = HospitalScenario(
            hospital_name="Chirurgie",
            total_days=7,
            doctors=self.doctors,
            start_weekday=0,
            weekday_day_doctors=2,
            weekend_day_doctors=2,
            weekday_night_doctors=2,
            weekend_night_doctors=2,
        )
        weekend_only_together = DoctorPairRule(
            mode=PAIR_FORBIDDEN_TOGETHER,
            primary_doctor="Adam",
            related_doctors=["Barbora"],
            active_weekdays=[0, 1, 2, 3, 4],
        )
        self.assertFalse(weekend_only_together.is_partial_valid([(0, 1)], 0, pair_scenario))

        saturday_assignments = [(2, 3)] * 10 + [(0, 1)]
        self.assertTrue(weekend_only_together.is_partial_valid(saturday_assignments, 10, pair_scenario))

        supervisor_rule = DoctorPairRule(
            mode=PAIR_REQUIRES_PARTNER,
            primary_doctor="David",
            related_doctors=["Adam", "Barbora"],
        )
        self.assertFalse(supervisor_rule.is_partial_valid([(2, 3)], 0, pair_scenario))
        self.assertTrue(supervisor_rule.is_partial_valid([(0, 3)], 0, pair_scenario))

    def test_rule_factory_roundtrip_and_unknown_type_error(self):
        """Ověří rekonstrukci všech pravidel přes RuleFactory a vyhození chyby u neznámého typu."""
        rules_list = [
            MaxOneShiftPerDayRule(),
            RestAfterNightShiftRule(),
            MaxConsecutiveRule(3, CONSECUTIVE_WORKING_DAYS, "Adam"),
            DoctorAvailabilityRule("Barbora", forbidden_days=[1], allowed_shift_type=SHIFT_NIGHT),
            ShiftCountLimitRule("Cyril", SCOPE_PER_WEEK, SHIFT_DAY, 1, 3),
            DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam"]),
        ]
        serialized = [rule.to_dictionary() for rule in rules_list]
        reconstructed = RuleFactory.create_rules_list(serialized)
        self.assertEqual(len(reconstructed), 6)
        for index in range(len(reconstructed)):
            self.assertEqual(reconstructed[index].to_dictionary(), serialized[index])
            self.assertTrue(len(reconstructed[index].describe()) > 5)

        with self.assertRaises(ValueError):
            RuleFactory.create_rule({"type": "NON_EXISTENT_RULE"})


if __name__ == "__main__":
    unittest.main()
