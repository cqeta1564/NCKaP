"""Generátor kombinací (yield), kontrola proveditelnosti a backtracking řešič."""

from src.model import DoctorAvailabilityRule, HospitalScenario, MaxOneShiftPerDayRule


def generate_combinations(items: list, selection_count: int):
    """Generuje k-prvkové kombinace bez opakování pomocí yield."""
    if selection_count < 0:
        raise ValueError("Počet prvků musí být nezáporný.")
    if selection_count == 0:
        yield ()
        return
    if selection_count > len(items):
        return
    for position in range(len(items) - selection_count + 1):
        for tail in generate_combinations(items[position + 1:], selection_count - 1):
            yield (items[position],) + tail


def has_qualifications(doctor_indices: tuple, required: dict, doctors: list) -> bool:
    """Ověří, zda skupina lékařů splňuje všechny požadované atestace směny."""
    for qualification, minimum in required.items():
        found = 0
        for index in doctor_indices:
            if qualification.lower() in doctors[index].qualifications:
                found += 1
        if found < minimum:
            return False
    return True


def build_allowed_doctors(scenario: HospitalScenario) -> list:
    """Pro každou směnu vybere lékaře, které nevylučuje pravidlo dostupnosti."""
    allowed_per_slot = []
    for slot_index in range(scenario.total_slots):
        candidates = []
        for doctor_index in range(len(scenario.doctors)):
            allowed = True
            for rule in scenario.rules:
                if isinstance(rule, DoctorAvailabilityRule) and not rule.allows(doctor_index, slot_index, scenario):
                    allowed = False
                    break
            if allowed:
                candidates.append(doctor_index)
        allowed_per_slot.append(candidates)
    return allowed_per_slot


def check_feasibility(scenario: HospitalScenario, allowed_per_slot: list) -> tuple:
    """Před startem rychle ověří, zda má oddělení dost dostupných lékařů a atestací."""
    for slot_index in range(scenario.total_slots):
        candidates = allowed_per_slot[slot_index]
        required = scenario.day_qualifications if slot_index % 2 == 0 else scenario.night_qualifications
        if len(candidates) < scenario.required_doctors(slot_index):
            return False, f"Směna {slot_index + 1}: nedostatek lékařů."
        if not has_qualifications(tuple(candidates), required, scenario.doctors):
            return False, f"Směna {slot_index + 1}: chybí požadovaná atestace."

    has_one_per_day = False
    for rule in scenario.rules:
        if isinstance(rule, MaxOneShiftPerDayRule) and rule.doctor_name is None:
            has_one_per_day = True
    if has_one_per_day:
        for day_index in range(scenario.total_days):
            day_slot = day_index * 2
            needed = scenario.required_doctors(day_slot) + scenario.required_doctors(day_slot + 1)
            available = set(allowed_per_slot[day_slot]).union(set(allowed_per_slot[day_slot + 1]))
            if len(available) < needed:
                return False, f"Den {day_index + 1}: potřeba {needed} lékařů, dostupných jen {len(available)}."
    return True, "OK"


def is_slot_valid(assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
    """Ověří atestace a všechna pravidla pro právě obsazenou směnu."""
    required = scenario.day_qualifications if slot_index % 2 == 0 else scenario.night_qualifications
    if len(required) > 0 and not has_qualifications(assignments[slot_index], required, scenario.doctors):
        return False
    for rule in scenario.rules:
        if not rule.is_partial_valid(assignments, slot_index, scenario):
            return False
    return True


def order_candidates(candidates: list, shift_counts: list, slot_index: int, scenario: HospitalScenario) -> list:
    """Seřadí kandidáty podle nejmenšího počtu dosavadních směn a preference."""
    shift_type = "DAY" if slot_index % 2 == 0 else "NIGHT"
    ranked = []
    for doctor_index in candidates:
        preference = scenario.doctors[doctor_index].preferred_shift_type
        penalty = 0 if preference == shift_type or preference == "ANY" else 1
        ranked.append((shift_counts[doctor_index], penalty, doctor_index))
    ranked.sort()
    ordered = []
    for item in ranked:
        ordered.append(item[2])
    return ordered


def count_shifts(assignments: list, doctors_count: int) -> list:
    """Spočítá dosud přiřazené směny jednotlivým lékařům."""
    counts = [0] * doctors_count
    for slot_doctors in assignments:
        for doctor_index in slot_doctors:
            counts[doctor_index] += 1
    return counts


def generate_prefixes(scenario: HospitalScenario, allowed_per_slot: list, target_count: int) -> tuple:
    """Rozvětví začátek rozpisu na disjunktní prefixy pro paralelní procesy."""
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
    """Rekurzivně zkouší kombinace lékařů na směně slot_index s návratem."""
    if should_stop():
        return
    if slot_index == scenario.total_slots:
        on_solution(tuple(assignments))
        return
    ordered = order_candidates(allowed_per_slot[slot_index], shift_counts, slot_index, scenario)
    for combination in generate_combinations(ordered, scenario.required_doctors(slot_index)):
        if should_stop():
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
