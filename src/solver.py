"""Jednoduchý generátor kombinací (yield) a backtracking řešič rozpisů směn."""

from src.model import HospitalScenario, SHIFT_ANY, Schedule
from src.rules import RULE_DOCTOR_AVAILABILITY, RULE_MAX_ONE_PER_DAY


def generate_combinations(items: list, selection_count: int):
    """Postupně generuje všechny k-prvkové kombinace bez opakování pomocí yield."""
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
    """Vyhledává přípustné rozpisy postupným zkoušením směn s návratem (backtracking)."""

    def __init__(self, scenario: HospitalScenario):
        """Připraví seznamy povolených lékařů pro každou směnu před začátkem hledání."""
        self._scenario = scenario
        self._doctors = scenario.doctors
        self._slots = scenario.shift_slots
        self._rules = scenario.rules
        self._dynamic_rules = []
        for rule in self._rules:
            if rule.rule_type != RULE_DOCTOR_AVAILABILITY:
                self._dynamic_rules.append(rule)

        self._has_preferences = False
        for doctor in self._doctors:
            if doctor.preferred_shift_type != SHIFT_ANY:
                self._has_preferences = True

        self._allowed = []
        for slot in self._slots:
            candidates = []
            for doctor_index in range(len(self._doctors)):
                if self._is_statically_allowed(doctor_index, slot):
                    candidates.append(doctor_index)
            self._allowed.append(candidates)

        self._limit_count = None
        self._max_stored = 100
        self._found_count = 0
        self._stored_schedules = []

    def _is_statically_allowed(self, doctor_index: int, slot) -> bool:
        """Ověří u všech pravidel, zda lékař na směnu vůbec smí nastoupit."""
        for rule in self._rules:
            if not rule.is_doctor_allowed_on_slot(doctor_index, slot, self._scenario):
                return False
        return True

    def check_feasibility(self) -> tuple:
        """Před startem rychle zjistí, zda má oddělení dost lékařů a atestací."""
        for index in range(len(self._slots)):
            slot = self._slots[index]
            candidates = self._allowed[index]
            if len(candidates) < slot.required_doctors_count:
                return False, f"{slot}: potřeba {slot.required_doctors_count} lékařů, dostupných {len(candidates)}."
            candidate_doctors = []
            for doctor_index in candidates:
                candidate_doctors.append(self._doctors[doctor_index])
            if not slot.are_qualifications_satisfied(candidate_doctors):
                return False, f"{slot}: dostupní lékaři nesplňují požadované atestace."

        has_one_per_day = False
        for rule in self._rules:
            if rule.rule_type == RULE_MAX_ONE_PER_DAY and rule.doctor_name is None:
                has_one_per_day = True

        if has_one_per_day:
            for day_index in range(self._scenario.total_days):
                day_slot = day_index * 2
                needed = self._slots[day_slot].required_doctors_count + self._slots[day_slot + 1].required_doctors_count
                available = set(self._allowed[day_slot]).union(set(self._allowed[day_slot + 1]))
                if len(available) < needed:
                    return False, f"Den {day_index + 1}: potřeba {needed} různých lékařů, dostupných {len(available)}."
        return True, "Předběžná kontrola proběhla úspěšně."

    def _order_candidates(self, slot_index: int, shift_counts: list) -> list:
        """Seřadí lékaře tak, aby přednost dostali nejméně vytížení s odpovídající preferencí."""
        candidates = self._allowed[slot_index]
        slot = self._slots[slot_index]
        if not self._has_preferences and slot.required_doctors_count == 1:
            return candidates
        ranked = []
        for doctor_index in candidates:
            penalty = 0 if self._doctors[doctor_index].prefers_shift(slot.shift_type) else 1
            ranked.append((shift_counts[doctor_index], penalty, doctor_index))
        ranked.sort()
        ordered = []
        for item in ranked:
            ordered.append(item[2])
        return ordered

    def _is_slot_valid(self, assignments: list, slot_index: int) -> bool:
        """Ověří atestace i všechna dynamická pravidla pro právě obsazenou směnu."""
        slot = self._slots[slot_index]
        if len(slot.required_qualifications) > 0:
            assigned_doctors = []
            for doctor_index in assignments[slot_index]:
                assigned_doctors.append(self._doctors[doctor_index])
            if not slot.are_qualifications_satisfied(assigned_doctors):
                return False
        for rule in self._dynamic_rules:
            if not rule.is_partial_valid(assignments, slot_index, self._scenario):
                return False
        return True

    def _count_shifts(self, partial: list) -> list:
        """Spočítá, kolik směn má zatím každý lékař přiřazeno."""
        counts = [0] * len(self._doctors)
        for slot_doctors in partial:
            for doctor_index in slot_doctors:
                counts[doctor_index] += 1
        return counts

    def generate_prefixes(self, target_count: int) -> tuple:
        """Rozdělí začátek stromu na nezávislé prefixy pro paralelní procesy."""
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
        """Spustí backtracking do hloubky z daného prefixu."""
        assignments = list(prefix)
        shift_counts = self._count_shifts(assignments)
        if start_slot >= len(self._slots):
            for rule in self._rules:
                if not rule.is_complete_valid(assignments, self._scenario):
                    return
            on_solution(assignments)
            return
        self._backtrack(start_slot, assignments, shift_counts, on_solution, should_stop)

    def _backtrack(self, slot_index: int, assignments: list, shift_counts: list, on_solution, should_stop):
        """Rekurzivně zkouší kombinace lékařů pro směnu slot_index a při chybě se vrací."""
        if should_stop is not None and should_stop():
            return
        required = self._slots[slot_index].required_doctors_count
        ordered = self._order_candidates(slot_index, shift_counts)
        for combination in generate_combinations(ordered, required):
            if should_stop is not None and should_stop():
                return
            normalized = tuple(sorted(combination))
            assignments.append(normalized)
            if self._is_slot_valid(assignments, slot_index):
                for doctor_index in normalized:
                    shift_counts[doctor_index] += 1
                if slot_index + 1 == len(self._slots):
                    on_solution(assignments)
                else:
                    self._backtrack(slot_index + 1, assignments, shift_counts, on_solution, should_stop)
                for doctor_index in normalized:
                    shift_counts[doctor_index] -= 1
            assignments.pop()

    def _collect_solution(self, valid_assignments: list):
        """Započítá nalezený rozpis při sekvenčním běhu a uloží jej do paměti."""
        if self._limit_count is not None and self._found_count >= self._limit_count:
            return
        self._found_count += 1
        if len(self._stored_schedules) < self._max_stored:
            self._stored_schedules.append(Schedule(valid_assignments))

    def _limit_reached(self) -> bool:
        """Zjistí, zda už sekvenční hledání dosáhlo požadovaného limitu."""
        return self._limit_count is not None and self._found_count >= self._limit_count

    def solve(self, limit_count=None, max_stored: int = 100) -> tuple:
        """Spustí jednoduché sekvenční vyhledávání (využíváno hlavně v testech)."""
        feasible, unused_reason = self.check_feasibility()
        if not feasible:
            return [], 0
        self._limit_count = limit_count
        self._max_stored = max_stored
        self._found_count = 0
        self._stored_schedules = []
        self.search_from_prefix([], 0, self._collect_solution, self._limit_reached)
        return self._stored_schedules, self._found_count
