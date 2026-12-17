"""Generátor kombinací (yield) a jednoduchý backtracking řešič rozpisů."""

from src.model import HospitalScenario, SHIFT_ANY
from src.rules import MaxOneShiftPerDayRule


def generate_combinations(items: list, selection_count: int):
    """Postupně generuje k-prvkové kombinace bez opakování pomocí yield."""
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


def qualifications_satisfied(doctor_indices: tuple, required: dict, doctors: list) -> bool:
    """Ověří, zda skupina lékařů splňuje požadované atestace směny."""
    for qualification_name, minimum_count in required.items():
        found_count = 0
        for doctor_index in doctor_indices:
            if doctors[doctor_index].has_qualification(qualification_name):
                found_count += 1
        if found_count < minimum_count:
            return False
    return True


def build_allowed_doctors(scenario: HospitalScenario) -> list:
    """Pro každou směnu najde seznam lékařů, kteří na ni staticky smějí nastoupit."""
    allowed_per_slot = []
    for slot_index in range(scenario.total_slots):
        candidates = []
        for doctor_index in range(len(scenario.doctors)):
            allowed = True
            for rule in scenario.rules:
                if not rule.is_doctor_allowed(doctor_index, slot_index, scenario):
                    allowed = False
                    break
            if allowed:
                candidates.append(doctor_index)
        allowed_per_slot.append(candidates)
    return allowed_per_slot


def check_feasibility(scenario: HospitalScenario, allowed_per_slot: list) -> tuple:
    """Rychle ověří před startem, zda má každá směna a den dost dostupných lékařů."""
    for slot_index in range(scenario.total_slots):
        candidates = allowed_per_slot[slot_index]
        if len(candidates) < scenario.required_doctors(slot_index):
            return False, f"Směna {slot_index + 1}: nedostatek dostupných lékařů."
        if not qualifications_satisfied(tuple(candidates), scenario.required_qualifications(slot_index), scenario.doctors):
            return False, f"Směna {slot_index + 1}: dostupní lékaři nesplňují požadované atestace."

    has_global_one_per_day = False
    for rule in scenario.rules:
        if isinstance(rule, MaxOneShiftPerDayRule) and rule.doctor_name is None:
            has_global_one_per_day = True

    if has_global_one_per_day:
        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            needed = scenario.required_doctors(day_slot) + scenario.required_doctors(day_slot + 1)
            available = set(allowed_per_slot[day_slot]).union(set(allowed_per_slot[day_slot + 1]))
            if len(available) < needed:
                return False, f"Den {day_index + 1}: potřeba {needed} různých lékařů, dostupných jen {len(available)}."
    return True, "Předběžná kontrola v pořádku."


def is_slot_valid(assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
    """Ověří atestace a všechna pravidla pro právě obsazenou směnu."""
    required = scenario.required_qualifications(slot_index)
    if len(required) > 0 and not qualifications_satisfied(assignments[slot_index], required, scenario.doctors):
        return False
    for rule in scenario.rules:
        if not rule.is_partial_valid(assignments, slot_index, scenario):
            return False
    return True


def order_candidates(candidates: list, shift_counts: list, slot_index: int, scenario: HospitalScenario) -> list:
    """Seřadí kandidáty tak, aby přednost dostali nejméně vytížení s preferencí dané směny."""
    shift_type = scenario.slot_type(slot_index)
    ranked = []
    for doctor_index in candidates:
        preference = scenario.doctors[doctor_index].preferred_shift_type
        penalty = 0 if preference == shift_type or preference == SHIFT_ANY else 1
        ranked.append((shift_counts[doctor_index], penalty, doctor_index))
    ranked.sort()
    ordered = []
    for item in ranked:
        ordered.append(item[2])
    return ordered


def count_shifts(assignments: list, doctors_count: int) -> list:
    """Spočítá dosavadní počet směn každého lékaře."""
    counts = [0] * doctors_count
    for slot_doctors in assignments:
        for doctor_index in slot_doctors:
            counts[doctor_index] += 1
    return counts


def generate_prefixes(scenario: HospitalScenario, allowed_per_slot: list, target_count: int) -> tuple:
    """Rozvětví první směny do nezávislých prefixů pro paralelní procesy."""
    prefixes = [[]]
    slot_index = 0
    max_depth = max(1, scenario.total_slots - 1)
    while slot_index < max_depth and 0 < len(prefixes) < target_count:
        next_prefixes = []
        required = scenario.required_doctors(slot_index)
        for prefix in prefixes:
            ordered = order_candidates(allowed_per_slot[slot_index], count_shifts(prefix, len(scenario.doctors)), slot_index, scenario)
            for combination in generate_combinations(ordered, required):
                candidate = prefix + [tuple(sorted(combination))]
                if is_slot_valid(candidate, slot_index, scenario):
                    next_prefixes.append(candidate)
        prefixes = next_prefixes
        slot_index += 1
    return prefixes, slot_index


def backtrack(scenario: HospitalScenario, allowed_per_slot: list, slot_index: int,
              assignments: list, shift_counts: list, on_solution, should_stop):
    """Rekurzivně zkouší kombinace lékařů na směně slot_index a při neplatnosti se vrací."""
    if should_stop is not None and should_stop():
        return
    if slot_index == scenario.total_slots:
        on_solution(tuple(assignments))
        return
    required = scenario.required_doctors(slot_index)
    ordered = order_candidates(allowed_per_slot[slot_index], shift_counts, slot_index, scenario)
    for combination in generate_combinations(ordered, required):
        if should_stop is not None and should_stop():
            return
        normalized = tuple(sorted(combination))
        assignments.append(normalized)
        if is_slot_valid(assignments, slot_index, scenario):
            for doctor_index in normalized:
                shift_counts[doctor_index] += 1
            backtrack(scenario, allowed_per_slot, slot_index + 1, assignments, shift_counts, on_solution, should_stop)
            for doctor_index in normalized:
                shift_counts[doctor_index] -= 1
        assignments.pop()
