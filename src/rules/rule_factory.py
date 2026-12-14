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
        """
        Vytvoří instanci pravidla odpovídající zadanému konfiguračnímu slovníku.

        :param rule_data: Slovník obsahující klíč type a parametry příslušného pravidla.
        :return: Instance třídy implementující SchedulingRuleInterface.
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
                max_consecutive=rule_data["max_consecutive"],
                mode=rule_data.get("mode", CONSECUTIVE_WORKING_DAYS),
                doctor_name=rule_data.get("doctor_name"),
            )

        if rule_type == RULE_DOCTOR_AVAILABILITY:
            return DoctorAvailabilityRule(
                doctor_name=rule_data["doctor_name"],
                forbidden_days=rule_data.get("forbidden_days"),
                forbidden_weekdays=rule_data.get("forbidden_weekdays"),
                exception_days=rule_data.get("exception_days"),
                allowed_shift_type=rule_data.get("allowed_shift_type", SHIFT_ANY),
                from_day=rule_data.get("from_day", 0),
                to_day=rule_data.get("to_day"),
            )

        if rule_type == RULE_SHIFT_COUNT_LIMIT:
            return ShiftCountLimitRule(
                doctor_name=rule_data.get("doctor_name"),
                scope=rule_data.get("scope", SCOPE_TOTAL),
                shift_type=rule_data.get("shift_type", SHIFT_ANY),
                min_shifts=rule_data.get("min_shifts", 0),
                max_shifts=rule_data.get("max_shifts"),
            )

        if rule_type == RULE_DOCTOR_PAIR:
            return DoctorPairRule(
                mode=rule_data["mode"],
                primary_doctor=rule_data["primary_doctor"],
                related_doctors=rule_data["related_doctors"],
                active_weekdays=rule_data.get("active_weekdays"),
            )

        raise ValueError(f"Neznámý typ pravidla v konfiguraci: {rule_type}.")

    @staticmethod
    def create_rules_list(rules_data: list) -> list:
        """
        Vytvoří seznam instancí pravidel ze seznamu konfiguračních slovníků.

        :param rules_data: Seznam slovníků definujících jednotlivá pravidla.
        :return: Seznam instancí pravidel.
        """
        if type(rules_data) is not list:
            raise ValueError("Konfigurace pravidel musí být seznam slovníků.")
        return [RuleFactory.create_rule(item) for item in rules_data]
