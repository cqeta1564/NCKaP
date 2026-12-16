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
        """Připraví základní 4denní scénář se čtyřmi lékaři."""
        self.doctors = [Doctor("Adam", ["chirurgie"]), Doctor("Barbora", ["chirurgie"]), Doctor("Cyril"), Doctor("David")]
        self.scenario = HospitalScenario("Testovací oddělení", 4, self.doctors, 0, 1, 1, 1, 1)

    def test_interface_methods_raise_not_implemented_error(self):
        """Ověří, že přímé volání metod na SchedulingRuleInterface vyhodí NotImplementedError."""
        interface_instance = SchedulingRuleInterface()
        slot = self.scenario.get_slot(0)
        for call in (
            lambda: interface_instance.is_doctor_allowed_on_slot(0, slot, self.scenario),
            lambda: interface_instance.is_partial_valid([(0,)], 0, self.scenario),
            lambda: interface_instance.is_complete_valid([(0,)], self.scenario),
            lambda: interface_instance.to_dictionary(),
            lambda: interface_instance.describe(),
        ):
            with self.assertRaises(NotImplementedError):
                call()

    def test_core_shift_and_consecutive_rules(self):
        """Ověří zákaz 2 směn denně, odpočinek po noční a maximální souvislé řady."""
        one_per_day = MaxOneShiftPerDayRule()
        self.assertFalse(one_per_day.is_partial_valid([(0,), (0,)], 1, self.scenario))
        self.assertTrue(one_per_day.is_partial_valid([(0,), (1,)], 1, self.scenario))

        rest_rule = RestAfterNightShiftRule()
        self.assertFalse(rest_rule.is_partial_valid([(0,), (1,), (1,)], 2, self.scenario))
        self.assertTrue(rest_rule.is_partial_valid([(0,), (1,), (2,)], 2, self.scenario))

        night_rule = MaxConsecutiveRule(1, CONSECUTIVE_NIGHT_SHIFTS, "Cyril")
        self.assertFalse(night_rule.is_partial_valid([(0,), (2,), (1,), (2,)], 3, self.scenario))
        days_rule = MaxConsecutiveRule(2, CONSECUTIVE_WORKING_DAYS, "Adam")
        self.assertFalse(days_rule.is_partial_valid([(0,), (1,), (2,), (0,), (0,)], 4, self.scenario))

    def test_availability_limits_and_pair_rules(self):
        """Ověří dostupnost s výjimkou a intervalem, limity směn i párové vazby lékařů."""
        two_weeks = HospitalScenario("Měsíční oddělení", 8, self.doctors, 0)
        monday_rule = DoctorAvailabilityRule("Barbora", forbidden_weekdays=[0], exception_days=[7])
        self.assertFalse(monday_rule.is_doctor_allowed_on_slot(1, two_weeks.get_slot(0), two_weeks))
        self.assertTrue(monday_rule.is_doctor_allowed_on_slot(1, two_weeks.get_slot(14), two_weeks))

        window_rule = DoctorAvailabilityRule("Cyril", allowed_shift_type=SHIFT_DAY, from_day=0, to_day=1)
        self.assertFalse(window_rule.is_doctor_allowed_on_slot(2, self.scenario.get_slot(1), self.scenario))
        self.assertTrue(window_rule.is_doctor_allowed_on_slot(2, self.scenario.get_slot(5), self.scenario))

        self.assertFalse(ShiftCountLimitRule("Adam", SCOPE_TOTAL, max_shifts=1).is_partial_valid([(0,), (1,), (0,)], 2, self.scenario))
        min_day = ShiftCountLimitRule("David", SCOPE_PER_WEEK, SHIFT_DAY, min_shifts=2)
        self.assertFalse(min_day.is_partial_valid([(0,), (1,), (0,), (1,), (0,), (1,)], 5, self.scenario))

        pair_scenario = HospitalScenario("Chirurgie", 7, self.doctors, 0, 2, 2, 2, 2)
        weekday_forbid = DoctorPairRule(PAIR_FORBIDDEN_TOGETHER, "Adam", ["Barbora"], [0, 1, 2, 3, 4])
        self.assertFalse(weekday_forbid.is_partial_valid([(0, 1)], 0, pair_scenario))
        self.assertTrue(weekday_forbid.is_partial_valid([(2, 3)] * 10 + [(0, 1)], 10, pair_scenario))

        supervisor = DoctorPairRule(PAIR_REQUIRES_PARTNER, "David", ["Adam", "Barbora"])
        self.assertFalse(supervisor.is_partial_valid([(2, 3)], 0, pair_scenario))
        self.assertTrue(supervisor.is_partial_valid([(0, 3)], 0, pair_scenario))

    def test_rule_factory_roundtrip_and_unknown_type(self):
        """Ověří serializaci i rekonstrukci všech 6 typů pravidel přes RuleFactory."""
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
