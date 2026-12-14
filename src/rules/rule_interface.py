"""Modul definující rozhraní SchedulingRuleInterface pro všechna pravidla plánování."""

from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import ShiftSlot


class SchedulingRuleInterface:
    """Rozhraní, které musí implementovat každé tvrdé pravidlo omezující rozpis směn."""

    def is_doctor_allowed_on_slot(
        self,
        doctor_index: int,
        slot: ShiftSlot,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří statickou přípustnost jednoho lékaře na konkrétní směnu ještě před kombinováním.

        :param doctor_index: Index testovaného lékaře ve scénáři.
        :param slot: Cílová směna v kalendáři.
        :param scenario: Kompletní scénář nemocnice.
        :return: True, pokud lékař smí na dané směně sloužit, jinak False.
        """
        raise NotImplementedError("Metoda is_doctor_allowed_on_slot musí být implementována v potomkovi.")

    def is_partial_valid(
        self,
        assignments: list,
        slot_index: int,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří, zda částečně vyplněný rozpis po obsazení směny slot_index neporušuje pravidlo.

        :param assignments: Dosud přiřazené n-tice indexů lékařů od směny 0 po slot_index.
        :param slot_index: Index právě obsazené směny.
        :param scenario: Kompletní scénář nemocnice.
        :return: True, pokud částečný rozpis pravidlo splňuje, jinak False.
        """
        raise NotImplementedError("Metoda is_partial_valid musí být implementována v potomkovi.")

    def is_complete_valid(
        self,
        assignments: list,
        scenario: HospitalScenario,
    ) -> bool:
        """
        Ověří platnost kompletně obsazeného rozpisu vůči tomuto pravidlu.

        :param assignments: Seznam n-tic indexů lékařů pro všechny směny období.
        :param scenario: Kompletní scénář nemocnice.
        :return: True, pokud kompletní rozpis pravidlo splňuje, jinak False.
        """
        raise NotImplementedError("Metoda is_complete_valid musí být implementována v potomkovi.")

    def to_dictionary(self) -> dict:
        """
        Serializuje pravidlo do slovníku pro uložení do konfiguračního JSON souboru.

        :return: Slovník popisující typ a parametry pravidla.
        """
        raise NotImplementedError("Metoda to_dictionary musí být implementována v potomkovi.")

    def describe(self) -> str:
        """
        Vrátí lidsky čitelný popis pravidla v češtině pro výpis v uživatelském rozhraní.

        :return: Textový popis pravidla.
        """
        raise NotImplementedError("Metoda describe musí být implementována v potomkovi.")
