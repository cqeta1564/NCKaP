"""Modul implementující backtracking řešič rozpisů směn s ořezáváním stavového prostoru."""

from src.engine.combinations import generate_combinations
from src.model.doctor import SHIFT_ANY
from src.model.hospital_scenario import HospitalScenario
from src.model.schedule import Schedule
from src.rules.rules import (
    CONSECUTIVE_WORKING_DAYS,
    RULE_DOCTOR_AVAILABILITY,
    RULE_MAX_CONSECUTIVE,
    RULE_MAX_ONE_PER_DAY,
    RULE_REST_AFTER_NIGHT,
    RULE_SHIFT_COUNT_LIMIT,
    SCOPE_TOTAL,
)


class SequentialSolver:
    """Vyhledává přípustné rozpisy lékařských směn prohledáváním stavového prostoru s návratem."""

    def __init__(self, scenario: HospitalScenario):
        """Inicializuje řešič a předpočítá staticky povolené lékaře pro každou směnu.

        :param scenario: Scénář nemocnice s lékaři, směnami a pravidly.
        """
        self._scenario = scenario
        self._doctors = scenario.doctors
        self._slots = scenario.shift_slots
        self._rules = scenario.rules
        self._dynamic_rules = [
            rule for rule in self._rules if rule.to_dictionary().get("type") != RULE_DOCTOR_AVAILABILITY
        ]
        self._has_preferences = any(doctor.preferred_shift_type != SHIFT_ANY for doctor in self._doctors)
        self._allowed_doctors_per_slot = self._precompute_allowed_doctors()

    def _precompute_allowed_doctors(self) -> list:
        """Pro každou směnu sestaví seznam indexů lékařů, kteří na ní smějí staticky sloužit."""
        allowed_per_slot = []
        for slot in self._slots:
            candidates = []
            for doctor_index in range(len(self._doctors)):
                if all(rule.is_doctor_allowed_on_slot(doctor_index, slot, self._scenario) for rule in self._rules):
                    candidates.append(doctor_index)
            allowed_per_slot.append(candidates)
        return allowed_per_slot

    def _has_global_rule(self, rule_type: str) -> bool:
        """Zjistí, zda scénář obsahuje globální pravidlo zadaného typu pro všechny lékaře."""
        for rule in self._rules:
            definition = rule.to_dictionary()
            if definition.get("type") == rule_type and definition.get("doctor_name") is None:
                return True
        return False

    def check_feasibility(self) -> tuple:
        """Provede rychlou předběžnou kontrolu kapacity, atestací a konfliktů pravidel.

        :return: Dvojice (je_proveditelny: bool, zprava: str).
        """
        for slot_index in range(len(self._slots)):
            slot = self._slots[slot_index]
            candidates = self._allowed_doctors_per_slot[slot_index]
            if len(candidates) < slot.required_doctors_count:
                return False, f"{slot}: vyžadováno {slot.required_doctors_count} lékařů, dostupných pouze {len(candidates)}."
            if not slot.are_qualifications_satisfied([self._doctors[index] for index in candidates]):
                return False, f"{slot}: dostupní lékaři nesplňují požadované atestace směny."

        if self._has_global_rule(RULE_MAX_ONE_PER_DAY):
            for day_index in range(self._scenario.total_days):
                day_slot_index = day_index * 2
                needed = (
                    self._slots[day_slot_index].required_doctors_count
                    + self._slots[day_slot_index + 1].required_doctors_count
                )
                available_union = set(self._allowed_doctors_per_slot[day_slot_index]).union(
                    set(self._allowed_doctors_per_slot[day_slot_index + 1])
                )
                if len(available_union) < needed:
                    weekday_name = self._slots[day_slot_index].weekday_name()
                    return (
                        False,
                        f"Den {day_index + 1} ({weekday_name}): potřeba {needed} různých lékařů, "
                        f"k dispozici pouze {len(available_union)}.",
                    )

        conflict_found, conflict_message = self._check_minimum_shift_conflicts()
        if conflict_found:
            return False, conflict_message
        return True, "Předběžná kontrola kapacity, atestací a souladu pravidel proběhla úspěšně."

    def _check_minimum_shift_conflicts(self) -> tuple:
        """Zkontroluje, zda požadovaná minima směn nejsou ve sporu s dostupností lékařů."""
        one_per_day = self._has_global_rule(RULE_MAX_ONE_PER_DAY)
        for rule in self._rules:
            definition = rule.to_dictionary()
            min_required = definition.get("min_shifts", 0)
            if definition.get("type") != RULE_SHIFT_COUNT_LIMIT or min_required <= 0:
                continue
            target_name = definition.get("doctor_name")
            doctor_indices = (
                [self._scenario.get_doctor_index(target_name)]
                if target_name is not None else list(range(len(self._doctors)))
            )
            windows = (
                [(0, self._scenario.total_days - 1)]
                if definition.get("scope", SCOPE_TOTAL) == SCOPE_TOTAL
                else [(day, min(day + 6, self._scenario.total_days - 1)) for day in range(0, self._scenario.total_days, 7)]
            )
            shift_filter = definition.get("shift_type", SHIFT_ANY)
            for start_day, end_day in windows:
                for doctor_index in doctor_indices:
                    possible = self._count_possible_shifts(doctor_index, start_day, end_day, shift_filter, one_per_day)
                    if possible < min_required:
                        return (
                            True,
                            f"Konflikt pravidel pro lékaře {self._doctors[doctor_index].name} "
                            f"(dny {start_day + 1}..{end_day + 1}): minimum {min_required}, dostupných nejvýše {possible}.",
                        )
        return False, ""

    def _count_possible_shifts(self, doctor_index: int, start_day: int, end_day: int,
                               shift_filter: str, one_per_day: bool) -> int:
        """Spočítá horní odhad počtu směn, které lékař v daném intervalu dnů může odsloužit."""
        possible_count = 0
        for day_index in range(start_day, end_day + 1):
            day_matches = 0
            for offset in (0, 1):
                slot_index = day_index * 2 + offset
                slot = self._slots[slot_index]
                if slot.required_doctors_count > 0 and (shift_filter == SHIFT_ANY or slot.shift_type == shift_filter):
                    if doctor_index in self._allowed_doctors_per_slot[slot_index]:
                        day_matches += 1
            possible_count += 1 if one_per_day and day_matches > 1 else day_matches
        return possible_count

    def check_ethical_warnings(self) -> list:
        """Vrátí seznam etických a bezpečnostních varování k chybějícím ochranným pravidlům."""
        warnings = []
        if not self._has_global_rule(RULE_MAX_ONE_PER_DAY):
            warnings.append("Etické upozornění: Chybí globální zákaz dvou směn v jednom dni (riziko 24h služby).")
        if self._scenario.total_days >= 2 and not self._has_global_rule(RULE_REST_AFTER_NIGHT):
            warnings.append("Etické upozornění: Chybí globální povinný odpočinek po noční směně.")

        has_weekly_rest = any(
            rule.to_dictionary().get("type") == RULE_MAX_CONSECUTIVE
            and rule.to_dictionary().get("doctor_name") is None
            and rule.to_dictionary().get("mode") == CONSECUTIVE_WORKING_DAYS
            and rule.to_dictionary().get("max_consecutive", 999) <= 6
            for rule in self._rules
        )
        if self._scenario.total_days >= 7 and not has_weekly_rest:
            warnings.append("Etické upozornění: Pro období 7+ dnů chybí globální limit max. 6 pracovních dnů v řadě.")
        return warnings

    def _order_candidates_for_slot(self, slot_index: int, shift_counts: list) -> list:
        """Seřadí kandidáty podle dosavadního vytížení a měkké preference směny."""
        candidates = self._allowed_doctors_per_slot[slot_index]
        slot = self._slots[slot_index]
        if not self._has_preferences and slot.required_doctors_count == 1:
            return candidates
        return sorted(
            candidates,
            key=lambda doctor_index: (
                shift_counts[doctor_index],
                0 if self._doctors[doctor_index].prefers_shift(slot.shift_type) else 1,
                doctor_index,
            ),
        )

    def _is_slot_assignment_valid(self, assignments: list, slot_index: int) -> bool:
        """Ověří kvalifikační požadavky směny i všechna dynamická pravidla pro danou směnu."""
        slot = self._slots[slot_index]
        if slot.has_qualification_requirements:
            if not slot.are_qualifications_satisfied([self._doctors[index] for index in assignments[slot_index]]):
                return False
        return all(rule.is_partial_valid(assignments, slot_index, self._scenario) for rule in self._dynamic_rules)

    def _count_shifts(self, partial_assignments: list) -> list:
        """Spočítá dosud přidělené směny jednotlivým lékařům."""
        counts = [0] * len(self._doctors)
        for slot_doctors in partial_assignments:
            for doctor_index in slot_doctors:
                counts[doctor_index] += 1
        return counts

    def generate_prefixes(self, target_prefix_count: int, max_depth=None) -> tuple:
        """Rozvětví počáteční směny do šířky na disjunktní prefixy pro paralelní procesy.

        :param target_prefix_count: Cílový minimální počet nezávislých prefixových úloh.
        :param max_depth: Maximální hloubka rozvětvení směn nebo None.
        :return: Trojice (seznam_prefixu, index_nasledujici_smeny, navstivene_uzly).
        """
        is_feasible, unused_reason = self.check_feasibility()
        if not is_feasible:
            return [], 0, 0

        prefixes = [[]]
        current_slot_index = 0
        visited_nodes = 0
        depth_limit = len(self._slots) if max_depth is None else min(len(self._slots), max_depth)

        while current_slot_index < depth_limit and 0 < len(prefixes) < target_prefix_count:
            next_prefixes = []
            required = self._slots[current_slot_index].required_doctors_count
            for prefix in prefixes:
                ordered = self._order_candidates_for_slot(current_slot_index, self._count_shifts(prefix))
                for combination in generate_combinations(ordered, required):
                    visited_nodes += 1
                    candidate = prefix + [tuple(sorted(combination))]
                    if self._is_slot_assignment_valid(candidate, current_slot_index):
                        next_prefixes.append(candidate)
            prefixes = next_prefixes
            current_slot_index += 1
        return prefixes, current_slot_index, visited_nodes

    def search_from_prefix(self, prefix_assignments: list, start_slot_index: int,
                           on_solution, should_stop=None, on_node_visited=None) -> int:
        """Prohledá do hloubky podstrom stavového prostoru začínající zadaným prefixem.

        :param prefix_assignments: Počáteční platné obsazení směn 0 až start_slot_index - 1.
        :param start_slot_index: Index první neobsazené směny.
        :param on_solution: Callback volaný při nalezení platného rozpisu.
        :param should_stop: Volitelná funkce vracející True při požadavku na zastavení.
        :param on_node_visited: Volitelný callback volaný při návštěvě uzlu.
        :return: Počet navštívených uzlů v tomto podstromu.
        """
        assignments = list(prefix_assignments)
        shift_counts = self._count_shifts(assignments)
        total_slots = len(self._slots)
        visited_counter = [0]

        if start_slot_index >= total_slots:
            if all(rule.is_complete_valid(assignments, self._scenario) for rule in self._rules):
                on_solution(assignments)
            return 0

        def backtrack(slot_index: int):
            """Rekurzivně zkouší kombinace lékařů na směně slot_index s návratem."""
            if should_stop is not None and should_stop():
                return
            ordered = self._order_candidates_for_slot(slot_index, shift_counts)
            for combination in generate_combinations(ordered, self._slots[slot_index].required_doctors_count):
                if should_stop is not None and should_stop():
                    return
                visited_counter[0] += 1
                if on_node_visited is not None:
                    on_node_visited()
                normalized = tuple(sorted(combination))
                assignments.append(normalized)
                if self._is_slot_assignment_valid(assignments, slot_index):
                    for doctor_index in normalized:
                        shift_counts[doctor_index] += 1
                    if slot_index + 1 == total_slots:
                        on_solution(assignments)
                    else:
                        backtrack(slot_index + 1)
                    for doctor_index in normalized:
                        shift_counts[doctor_index] -= 1
                assignments.pop()

        backtrack(start_slot_index)
        return visited_counter[0]

    def solve(self, limit_count=None, max_stored_schedules: int = 100) -> tuple:
        """Spustí kompletní sekvenční vyhledávání přípustných rozpisů pro aktuální scénář.

        :param limit_count: Maximální počet hledaných rozpisů nebo None pro všechna řešení.
        :param max_stored_schedules: Maximální počet plných rozpisů uchovaných v paměti.
        :return: Trojice (ulozene_rozpisy, celkovy_pocet_nalezenych, navstivene_uzly).
        """
        if limit_count is not None and (type(limit_count) is not int or limit_count < 1):
            raise ValueError("Limit počtu řešení musí být kladné celé číslo nebo None.")
        if type(max_stored_schedules) is not int or max_stored_schedules < 1:
            raise ValueError("Kapacita ukládaných rozpisů musí být kladné celé číslo.")
        is_feasible, unused_reason = self.check_feasibility()
        if not is_feasible:
            return [], 0, 0

        stored_schedules = []
        found_counter = [0]

        def collect_solution(valid_assignments: list):
            """Započítá nalezené řešení a uloží jej do paměti v rámci kapacity."""
            if limit_count is not None and found_counter[0] >= limit_count:
                return
            found_counter[0] += 1
            if len(stored_schedules) < max_stored_schedules:
                stored_schedules.append(Schedule(valid_assignments))

        def reached_limit() -> bool:
            """Ověří, zda již bylo dosaženo požadovaného limitu řešení."""
            return limit_count is not None and found_counter[0] >= limit_count

        visited_nodes = self.search_from_prefix([], 0, collect_solution, reached_limit)
        return stored_schedules, found_counter[0], visited_nodes
