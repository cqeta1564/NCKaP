"""Modul definující rozhraní SchedulingRuleInterface pro všechna pravidla plánování."""

from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import ShiftSlot


class SchedulingRuleInterface:
    """Rozhraní, které musí implementovat každé tvrdé pravidlo omezující rozpis směn."""

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ověří statickou přípustnost jednoho lékaře na konkrétní směnu.

        :param doctor_index: Index testovaného lékaře.
        :param slot: Cílová směna v kalendáři.
        :param scenario: Scénář nemocnice.
        :return: True, pokud lékař na směně pracovat smí.
        """
        raise NotImplementedError("Metoda is_doctor_allowed_on_slot musí být implementována v potomkovi.")

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří platnost částečně vyplněného rozpisu po obsazení směny slot_index.

        :param assignments: Dosud přiřazené n-tice indexů lékařů.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Scénář nemocnice.
        :return: True, pokud částečný rozpis pravidlo splňuje.
        """
        raise NotImplementedError("Metoda is_partial_valid musí být implementována v potomkovi.")

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří platnost kompletního rozpisu vůči tomuto pravidlu.

        :param assignments: Obsazení všech směn v období.
        :param scenario: Scénář nemocnice.
        :return: True, pokud kompletní rozpis pravidlo splňuje.
        """
        raise NotImplementedError("Metoda is_complete_valid musí být implementována v potomkovi.")

    def to_dictionary(self) -> dict:
        """Serializuje pravidlo do slovníku pro uložení do JSON konfigurace."""
        raise NotImplementedError("Metoda to_dictionary musí být implementována v potomkovi.")

    def describe(self) -> str:
        """Vrátí čitelný český popis pravidla pro uživatelské rozhraní."""
        raise NotImplementedError("Metoda describe musí být implementována v potomkovi.")
