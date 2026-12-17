"""Generátor kombinací (yield), kontrola proveditelnosti a backtracking."""

from src.model import HospitalScenario


def generate_combinations(items: list, count: int):
    """Generuje k-prvkové kombinace bez opakování pomocí yield."""
    if count == 0:
        yield ()
        return
    if count < 0 or count > len(items):
        return
    for position in range(len(items) - count + 1):
        for tail in generate_combinations(items[position + 1:], count - 1):
            yield (items[position],) + tail


def has_qualifications(doctor_indices: tuple, required: dict, doctors: list) -> bool:
    """Ověří, zda skupina lékařů splňuje všechny požadované atestace."""
    for qualification, minimum in required.items():
        found = 0
        for index in doctor_indices:
            if qualification.lower() in doctors[index].qualifications:
                found += 1
        if found < minimum:
            return False
    return True


def prepare_allowed_and_check(scenario: HospitalScenario) -> tuple:
    """Sestaví seznamy dostupných lékařů pro směny a ověří proveditelnost."""
    allowed_per_slot = []
    for slot_index in range(scenario.total_slots):
        candidates = []
        for doctor_index in range(len(scenario.doctors)):
            allowed = True
            for rule in scenario.rules:
                if not rule.allows_doctor(doctor_index, slot_index, scenario):
                    allowed = False
                    break
            if allowed:
                candidates.append(doctor_index)
        required = scenario.day_qualifications if slot_index % 2 == 0 else scenario.night_qualifications
        if len(candidates) < scenario.required_doctors(slot_index) or not has_qualifications(tuple(candidates), required, scenario.doctors):
            return [], f"Směna {slot_index + 1}: nedostatek lékařů nebo atestací."
        allowed_per_slot.append(candidates)

    for rule in scenario.rules:
        if rule.rule_type == "MAX_ONE_SHIFT_PER_DAY" and rule.data.get("doctor_name") is None:
            for day in range(scenario.total_days):
                day_slot = day * 2
                needed = scenario.required_doctors(day_slot) + scenario.required_doctors(day_slot + 1)
                if len(set(allowed_per_slot[day_slot]).union(set(allowed_per_slot[day_slot + 1]))) < needed:
                    return [], f"Den {day + 1}: nedostatek různých lékařů pro denní a noční směnu."
            break
    return allowed_per_slot, "OK"


def is_slot_valid(assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
    """Ověří atestace a všechna pravidla pro právě obsazenou směnu."""
    required = scenario.day_qualifications if slot_index % 2 == 0 else scenario.night_qualifications
    if len(required) > 0 and not has_qualifications(assignments[slot_index], required, scenario.doctors):
        return False
    for rule in scenario.rules:
        if not rule.is_valid(assignments, slot_index, scenario):
            return False
    return True


def order_candidates(candidates: list, shift_counts: list, slot_index: int, scenario: HospitalScenario) -> list:
    """Seřadí kandidáty podle nejmenšího počtu směn a preference směny."""
    shift_type = "DAY" if slot_index % 2 == 0 else "NIGHT"
    ranked = []
    for doctor_index in candidates:
        preference = scenario.doctors[doctor_index].preferred_shift_type
        ranked.append((shift_counts[doctor_index], 0 if preference in (shift_type, "ANY") else 1, doctor_index))
    ranked.sort()
    ordered = []
    for item in ranked:
        ordered.append(item[2])
    return ordered


def count_shifts(assignments: list, doctors_count: int) -> list:
    """Spočítá dosud přidělené směny jednotlivým lékařům."""
    counts = [0] * doctors_count
    for slot_doctors in assignments:
        for doctor_index in slot_doctors:
            counts[doctor_index] += 1
    return counts


def generate_prefixes(scenario: HospitalScenario, allowed_per_slot: list, target_count: int) -> tuple:
    """Rozvětví začátek rozpisu na disjunktní prefixy pro paralelní procesy."""
    prefixes = [[]]
    slot_index = 0
    while slot_index < max(1, scenario.total_slots - 1) and 0 < len(prefixes) < target_count:
        next_prefixes = []
        for prefix in prefixes:
            ordered = order_candidates(allowed_per_slot[slot_index], count_shifts(prefix, len(scenario.doctors)), slot_index, scenario)
            for combination in generate_combinations(ordered, scenario.required_doctors(slot_index)):
                candidate = prefix + [tuple(sorted(combination))]
                if is_slot_valid(candidate, slot_index, scenario):
                    next_prefixes.append(candidate)
        prefixes = next_prefixes
        slot_index += 1
    return prefixes, slot_index


def backtrack(scenario: HospitalScenario, allowed_per_slot: list, slot_index: int,
              assignments: list, shift_counts: list, on_solution, should_stop):
    """Rekurzivně hledá platná přiřazení od směny slot_index s návratem."""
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
