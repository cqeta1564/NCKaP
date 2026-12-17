"""Generátor kombinací (yield) a backtracking řešič rozpisů směn."""

from src.model import HospitalScenario, SHIFT_ANY, Schedule
from src.rules import RULE_DOCTOR_AVAILABILITY, RULE_MAX_ONE_PER_DAY


def generate_combinations(items: list, selection_count: int):
    """Generuje k-prvkové kombinace bez opakování pomocí yield."""
    if selection_count < 0:
        raise ValueError("Počet prvků kombinace musí být nezáporný.")
    if selection_count == 0:
        yield ()
        return
    if selection_count > len(items):
        return
    for position in range(len(items) - selection_count + 1):
        for tail in generate_combinations(items[position + 1:], selection_count - 1):
            yield (items[position],) + tail


class SequentialSolver:
    """Vyhledává přípustné rozpisy prohledáváním stavového prostoru s návratem."""

    def __init__(self, scenario: HospitalScenario):
        """Předpočítá staticky dostupné lékaře pro každou směnu scénáře."""
        self._scenario = scenario
        self._doctors = scenario.doctors
        self._slots = scenario.shift_slots
        self._rules = scenario.rules
        self._dynamic_rules = [rule for rule in self._rules if rule.rule_type != RULE_DOCTOR_AVAILABILITY]
        self._has_preferences = any(doctor.preferred_shift_type != SHIFT_ANY for doctor in self._doctors)
        self._allowed = [
            [
                doctor_index for doctor_index in range(len(self._doctors))
                if all(rule.is_doctor_allowed_on_slot(doctor_index, slot, scenario) for rule in self._rules)
            ]
            for slot in self._slots
        ]

    def check_feasibility(self) -> tuple:
        """Ověří před spuštěním dostatek lékařů, atestací a denních kapacit."""
        for index in range(len(self._slots)):
            slot = self._slots[index]
            candidates = self._allowed[index]
            if len(candidates) < slot.required_doctors_count:
                return False, f"{slot}: potřeba {slot.required_doctors_count} lékařů, dostupných {len(candidates)}."
            if not slot.are_qualifications_satisfied([self._doctors[doctor_index] for doctor_index in candidates]):
                return False, f"{slot}: dostupní lékaři nesplňují požadované atestace."

        if any(rule.rule_type == RULE_MAX_ONE_PER_DAY and rule.doctor_name is None for rule in self._rules):
            for day_index in range(self._scenario.total_days):
                day_slot = day_index * 2
                needed = self._slots[day_slot].required_doctors_count + self._slots[day_slot + 1].required_doctors_count
                available = set(self._allowed[day_slot]).union(set(self._allowed[day_slot + 1]))
                if len(available) < needed:
                    return False, f"Den {day_index + 1}: potřeba {needed} různých lékařů, dostupných {len(available)}."
        return True, "Předběžná kontrola proběhla úspěšně."

    def _order_candidates(self, slot_index: int, shift_counts: list) -> list:
        """Seřadí dostupné lékaře podle zatížení a měkké preference směny."""
        candidates = self._allowed[slot_index]
        slot = self._slots[slot_index]
        if not self._has_preferences and slot.required_doctors_count == 1:
            return candidates
        return sorted(
            candidates,
            key=lambda doctor_index: (shift_counts[doctor_index], 0 if self._doctors[doctor_index].prefers_shift(slot.shift_type) else 1, doctor_index),
        )

    def _is_slot_valid(self, assignments: list, slot_index: int) -> bool:
        """Ověří atestace i dynamická pravidla pro právě obsazenou směnu."""
        slot = self._slots[slot_index]
        if len(slot.required_qualifications) > 0:
            if not slot.are_qualifications_satisfied([self._doctors[index] for index in assignments[slot_index]]):
                return False
        return all(rule.is_partial_valid(assignments, slot_index, self._scenario) for rule in self._dynamic_rules)

    def _count_shifts(self, partial: list) -> list:
        """Spočítá dosud přidělené směny jednotlivých lékařů."""
        counts = [0] * len(self._doctors)
        for slot_doctors in partial:
            for doctor_index in slot_doctors:
                counts[doctor_index] += 1
        return counts

    def generate_prefixes(self, target_count: int) -> tuple:
        """Rozvětví počáteční směny na disjunktní prefixy pro paralelní procesy."""
        feasible, unused_reason = self.check_feasibility()
        if not feasible:
            return [], 0
        prefixes = [[]]
        slot_index = 0
        max_depth = max(1, len(self._slots) - 1)
        while slot_index < max_depth and 0 < len(prefixes) < target_count:
            next_prefixes = []
            required = self._slots[slot_index].required_doctors_count
            for prefix in prefixes:
                ordered = self._order_candidates(slot_index, self._count_shifts(prefix))
                for combination in generate_combinations(ordered, required):
                    candidate = prefix + [tuple(sorted(combination))]
                    if self._is_slot_valid(candidate, slot_index):
                        next_prefixes.append(candidate)
            prefixes = next_prefixes
            slot_index += 1
        return prefixes, slot_index

    def search_from_prefix(self, prefix: list, start_slot: int, on_solution, should_stop=None):
        """Prohledá do hloubky podstrom začínající zadaným prefixem."""
        assignments = list(prefix)
        shift_counts = self._count_shifts(assignments)
        total_slots = len(self._slots)
        if start_slot >= total_slots:
            if all(rule.is_complete_valid(assignments, self._scenario) for rule in self._rules):
                on_solution(assignments)
            return

        def backtrack(slot_index: int):
            """Rekurzivně zkouší kombinace pro směnu slot_index."""
            if should_stop is not None and should_stop():
                return
            ordered = self._order_candidates(slot_index, shift_counts)
            for combination in generate_combinations(ordered, self._slots[slot_index].required_doctors_count):
                if should_stop is not None and should_stop():
                    return
                normalized = tuple(sorted(combination))
                assignments.append(normalized)
                if self._is_slot_valid(assignments, slot_index):
                    for doctor_index in normalized:
                        shift_counts[doctor_index] += 1
                    if slot_index + 1 == total_slots:
                        on_solution(assignments)
                    else:
                        backtrack(slot_index + 1)
                    for doctor_index in normalized:
                        shift_counts[doctor_index] -= 1
                assignments.pop()

        backtrack(start_slot)

    def solve(self, limit_count=None, max_stored: int = 100) -> tuple:
        """Spustí sekvenční vyhledávání rozpisů (s volitelným limitem)."""
        feasible, unused_reason = self.check_feasibility()
        if not feasible:
            return [], 0
        stored = []
        found = [0]

        def collect(valid_assignments: list):
            """Započítá nalezené řešení a uloží jej v rámci kapacity."""
            if limit_count is not None and found[0] >= limit_count:
                return
            found[0] += 1
            if len(stored) < max_stored:
                stored.append(Schedule(valid_assignments))

        self.search_from_prefix([], 0, collect, lambda: limit_count is not None and found[0] >= limit_count)
        return stored, found[0]
