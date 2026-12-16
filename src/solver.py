"""Generátor kombinací (yield) a sekvenční backtracking řešič rozpisů směn."""

from src.model import HospitalScenario, SHIFT_ANY, Schedule
from src.rules import RULE_DOCTOR_AVAILABILITY, RULE_MAX_ONE_PER_DAY, RULE_SHIFT_COUNT_LIMIT, SCOPE_TOTAL


def generate_combinations(items: list, selection_count: int):
    """Postupně generuje k-prvkové kombinace bez opakování pomocí yield."""
    if type(selection_count) is not int or selection_count < 0:
        raise ValueError("Počet prvků kombinace musí být nezáporné celé číslo.")
    if selection_count > len(items):
        return
    if selection_count == 0:
        yield ()
        return
    if selection_count == 1:
        for single_item in items:
            yield (single_item,)
        return
    yield from _combine_recursive(items, selection_count, 0, [])


def _combine_recursive(items: list, remaining_count: int, start_position: int, chosen: list):
    """Rekurzivně sestavuje kombinace se striktně rostoucími indexy."""
    if remaining_count == 0:
        yield tuple(chosen)
        return
    for position in range(start_position, len(items) - remaining_count + 1):
        chosen.append(items[position])
        yield from _combine_recursive(items, remaining_count - 1, position + 1, chosen)
        chosen.pop()


class SequentialSolver:
    """Vyhledává přípustné rozpisy směn backtrackingem s ořezáváním stavového prostoru."""

    def __init__(self, scenario: HospitalScenario):
        """Inicializuje řešič a předpočítá staticky povolené lékaře pro každou směnu."""
        self._scenario = scenario
        self._doctors = scenario.doctors
        self._slots = scenario.shift_slots
        self._rules = scenario.rules
        self._dynamic_rules = [rule for rule in self._rules if rule.rule_type != RULE_DOCTOR_AVAILABILITY]
        self._has_preferences = any(doctor.preferred_shift_type != SHIFT_ANY for doctor in self._doctors)
        self._allowed_per_slot = [
            [
                doctor_index for doctor_index in range(len(self._doctors))
                if all(rule.is_doctor_allowed_on_slot(doctor_index, slot, scenario) for rule in self._rules)
            ]
            for slot in self._slots
        ]

    def check_feasibility(self) -> tuple:
        """Provede rychlou kontrolu kapacity, atestací a konfliktů pravidel před startem."""
        for slot_index in range(len(self._slots)):
            slot = self._slots[slot_index]
            candidates = self._allowed_per_slot[slot_index]
            if len(candidates) < slot.required_doctors_count:
                return False, f"{slot}: potřeba {slot.required_doctors_count} lékařů, dostupných pouze {len(candidates)}."
            if not slot.are_qualifications_satisfied([self._doctors[index] for index in candidates]):
                return False, f"{slot}: dostupní lékaři nesplňují požadované atestace."

        has_global_one_per_day = any(
            rule.rule_type == RULE_MAX_ONE_PER_DAY and rule.doctor_name is None for rule in self._rules
        )
        if has_global_one_per_day:
            for day_index in range(self._scenario.total_days):
                day_slot = day_index * 2
                needed = self._slots[day_slot].required_doctors_count + self._slots[day_slot + 1].required_doctors_count
                available = set(self._allowed_per_slot[day_slot]).union(set(self._allowed_per_slot[day_slot + 1]))
                if len(available) < needed:
                    return False, f"Den {day_index + 1}: potřeba {needed} různých lékařů, dostupných pouze {len(available)}."

        for rule in self._rules:
            if rule.rule_type != RULE_SHIFT_COUNT_LIMIT or rule.min_shifts <= 0:
                continue
            doctor_indices = [self._scenario.get_doctor_index(rule.doctor_name)] if rule.doctor_name else list(range(len(self._doctors)))
            windows = (
                [(0, self._scenario.total_days - 1)] if rule.scope == SCOPE_TOTAL
                else [(day, min(day + 6, self._scenario.total_days - 1)) for day in range(0, self._scenario.total_days, 7)]
            )
            for start_day, end_day in windows:
                for doctor_index in doctor_indices:
                    possible = self._count_possible_shifts(doctor_index, start_day, end_day, rule.shift_type, has_global_one_per_day)
                    if possible < rule.min_shifts:
                        return False, f"Konflikt pravidel ({self._doctors[doctor_index].name}): minimum {rule.min_shifts}, dostupných nejvýše {possible}."
        return True, "Předběžná kontrola proběhla úspěšně."

    def _count_possible_shifts(self, doctor_index: int, start_day: int, end_day: int, shift_filter: str, one_per_day: bool) -> int:
        """Spočítá horní odhad směn, které může lékař v daném intervalu dnů odsloužit."""
        total = 0
        for day_index in range(start_day, end_day + 1):
            matches = 0
            for offset in (0, 1):
                slot_index = day_index * 2 + offset
                slot = self._slots[slot_index]
                if slot.required_doctors_count > 0 and (shift_filter == SHIFT_ANY or slot.shift_type == shift_filter):
                    if doctor_index in self._allowed_per_slot[slot_index]:
                        matches += 1
            total += 1 if one_per_day and matches > 1 else matches
        return total

    def _order_candidates(self, slot_index: int, shift_counts: list) -> list:
        """Seřadí kandidáty podle dosavadního zatížení a měkké preference směny."""
        candidates = self._allowed_per_slot[slot_index]
        slot = self._slots[slot_index]
        if not self._has_preferences and slot.required_doctors_count == 1:
            return candidates
        return sorted(
            candidates,
            key=lambda doctor_index: (shift_counts[doctor_index], 0 if self._doctors[doctor_index].prefers_shift(slot.shift_type) else 1, doctor_index),
        )

    def _is_slot_valid(self, assignments: list, slot_index: int) -> bool:
        """Ověří atestace a všechna dynamická pravidla pro právě obsazenou směnu."""
        slot = self._slots[slot_index]
        if len(slot.required_qualifications) > 0:
            if not slot.are_qualifications_satisfied([self._doctors[index] for index in assignments[slot_index]]):
                return False
        return all(rule.is_partial_valid(assignments, slot_index, self._scenario) for rule in self._dynamic_rules)

    def _count_shifts(self, partial: list) -> list:
        """Spočítá dosud přidělené směny jednotlivým lékařům."""
        counts = [0] * len(self._doctors)
        for slot_doctors in partial:
            for doctor_index in slot_doctors:
                counts[doctor_index] += 1
        return counts

    def generate_prefixes(self, target_count: int, max_depth=None) -> tuple:
        """Rozvětví počáteční směny do šířky na disjunktní prefixy pro paralelní procesy."""
        feasible, unused_reason = self.check_feasibility()
        if not feasible:
            return [], 0, 0
        prefixes = [[]]
        slot_index = 0
        visited = 0
        depth_limit = len(self._slots) if max_depth is None else min(len(self._slots), max_depth)
        while slot_index < depth_limit and 0 < len(prefixes) < target_count:
            next_prefixes = []
            required = self._slots[slot_index].required_doctors_count
            for prefix in prefixes:
                ordered = self._order_candidates(slot_index, self._count_shifts(prefix))
                for combination in generate_combinations(ordered, required):
                    visited += 1
                    candidate = prefix + [tuple(sorted(combination))]
                    if self._is_slot_valid(candidate, slot_index):
                        next_prefixes.append(candidate)
            prefixes = next_prefixes
            slot_index += 1
        return prefixes, slot_index, visited

    def search_from_prefix(self, prefix: list, start_slot: int, on_solution, should_stop=None, on_node_visited=None) -> int:
        """Prohledá do hloubky podstrom stavového prostoru začínající daným prefixem."""
        assignments = list(prefix)
        shift_counts = self._count_shifts(assignments)
        total_slots = len(self._slots)
        visited = [0]
        if start_slot >= total_slots:
            if all(rule.is_complete_valid(assignments, self._scenario) for rule in self._rules):
                on_solution(assignments)
            return 0

        def backtrack(slot_index: int):
            """Rekurzivně obsazuje směny od slot_index s okamžitým ořezáváním."""
            if should_stop is not None and should_stop():
                return
            ordered = self._order_candidates(slot_index, shift_counts)
            for combination in generate_combinations(ordered, self._slots[slot_index].required_doctors_count):
                if should_stop is not None and should_stop():
                    return
                visited[0] += 1
                if on_node_visited is not None:
                    on_node_visited()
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
        return visited[0]

    def solve(self, limit_count=None, max_stored: int = 100) -> tuple:
        """Spustí sekvenční vyhledávání přípustných rozpisů (s volitelným limitem)."""
        feasible, unused_reason = self.check_feasibility()
        if not feasible:
            return [], 0, 0
        stored = []
        found = [0]

        def collect(valid_assignments: list):
            """Započítá nalezený rozpis a uloží jej do paměti v rámci kapacity."""
            if limit_count is not None and found[0] >= limit_count:
                return
            found[0] += 1
            if len(stored) < max_stored:
                stored.append(Schedule(valid_assignments))

        visited = self.search_from_prefix([], 0, collect, lambda: limit_count is not None and found[0] >= limit_count)
        return stored, found[0], visited
