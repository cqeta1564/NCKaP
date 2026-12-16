"""Modul implementující návrhový vzor Factory Method pro vytváření pravidel z konfigurace."""

from src.model.doctor import SHIFT_ANY
from src.rules.rule_interface import SchedulingRuleInterface
from src.rules.rules import (
    CONSECUTIVE_WORKING_DAYS,
    DoctorAvailabilityRule,
    DoctorPairRule,
    MaxConsecutiveRule,
    MaxOneShiftPerDayRule,
    RULE_DOCTOR_AVAILABILITY,
    RULE_DOCTOR_PAIR,
    RULE_MAX_CONSECUTIVE,
    RULE_MAX_ONE_PER_DAY,
    RULE_REST_AFTER_NIGHT,
    RULE_SHIFT_COUNT_LIMIT,
    RestAfterNightShiftRule,
    SCOPE_TOTAL,
    ShiftCountLimitRule,
)


class RuleFactory:
    """Tovární třída převádějící konfigurační slovníky na konkrétní instance pravidel."""

    @staticmethod
    def create_rule(rule_data: dict) -> SchedulingRuleInterface:
        """Vytvoří instanci pravidla odpovídající zadanému konfiguračnímu slovníku.

        :param rule_data: Slovník obsahující klíč type a parametry pravidla.
        :return: Instance pravidla implementující SchedulingRuleInterface.
        """
        if type(rule_data) is not dict or "type" not in rule_data:
            raise ValueError("Definice pravidla musí být slovník obsahující klíč 'type'.")

        rule_type = str(rule_data["type"]).strip().upper()
        if rule_type == RULE_MAX_ONE_PER_DAY:
            return MaxOneShiftPerDayRule(doctor_name=rule_data.get("doctor_name"))
        if rule_type == RULE_REST_AFTER_NIGHT:
            return RestAfterNightShiftRule(doctor_name=rule_data.get("doctor_name"))
        if rule_type == RULE_MAX_CONSECUTIVE:
            return MaxConsecutiveRule(
                rule_data["max_consecutive"],
                rule_data.get("mode", CONSECUTIVE_WORKING_DAYS),
                rule_data.get("doctor_name"),
            )
        if rule_type == RULE_DOCTOR_AVAILABILITY:
            return DoctorAvailabilityRule(
                rule_data["doctor_name"],
                rule_data.get("forbidden_days"),
                rule_data.get("forbidden_weekdays"),
                rule_data.get("exception_days"),
                rule_data.get("allowed_shift_type", SHIFT_ANY),
                rule_data.get("from_day", 0),
                rule_data.get("to_day"),
            )
        if rule_type == RULE_SHIFT_COUNT_LIMIT:
            return ShiftCountLimitRule(
                rule_data.get("doctor_name"),
                rule_data.get("scope", SCOPE_TOTAL),
                rule_data.get("shift_type", SHIFT_ANY),
                rule_data.get("min_shifts", 0),
                rule_data.get("max_shifts"),
            )
        if rule_type == RULE_DOCTOR_PAIR:
            return DoctorPairRule(
                rule_data["mode"],
                rule_data["primary_doctor"],
                rule_data["related_doctors"],
                rule_data.get("active_weekdays"),
            )
        raise ValueError(f"Neznámý typ pravidla v konfiguraci: {rule_type}.")

    @staticmethod
    def create_rules_list(rules_data: list) -> list:
        """Vytvoří seznam instancí pravidel ze seznamu konfiguračních slovníků."""
        if type(rules_data) is not list:
            raise ValueError("Konfigurace pravidel musí být seznam slovníků.")
        return [RuleFactory.create_rule(item) for item in rules_data]
