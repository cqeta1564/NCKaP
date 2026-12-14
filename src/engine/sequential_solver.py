"""Modul implementující backtracking řešič rozpisů směn s ořezáváním stavového prostoru."""

from src.engine.combinations import generate_combinations
from src.model.hospital_scenario import HospitalScenario
from src.model.schedule import Schedule
from src.rules.rules import RULE_MAX_ONE_PER_DAY


class SequentialSolver:
    """Vyhledává přípustné rozpisy lékařských směn prohledáváním stavového prostoru s návratem."""

    def __init__(self, scenario: HospitalScenario):
        """
        Inicializuje řešič a předpočítá staticky povolené lékaře pro každou směnu.

        :param scenario: Kompletní scénář nemocnice s lékaři, směnami a pravidly.
        """
        self._scenario = scenario
        self._doctors = scenario.doctors
        self._slots = scenario.shift_slots
        self._rules = scenario.rules
        self._allowed_doctors_per_slot = self._precompute_allowed_doctors()

    def _precompute_allowed_doctors(self) -> list:
        """
        Pro každou směnu sestaví seznam indexů lékařů, kteří na ní smějí staticky sloužit.

        :return: Seznam seznamů povolených indexů lékařů pro jednotlivé směny.
        """
        allowed_per_slot = []
        for slot in self._slots:
            slot_candidates = []
            for doctor_index in range(len(self._doctors)):
                if self._is_doctor_statically_allowed(doctor_index, slot):
                    slot_candidates.append(doctor_index)
            allowed_per_slot.append(slot_candidates)
        return allowed_per_slot

    def _is_doctor_statically_allowed(self, doctor_index: int, slot) -> bool:
        """
        Ověří u všech pravidel, zda daný lékař smí na danou směnu vůbec nastoupit.

        :param doctor_index: Index lékaře.
        :param slot: Směna v kalendáři.
        :return: True, pokud žádné pravidlo lékaře ze směny předem nevylučuje.
        """
        for rule in self._rules:
            if not rule.is_doctor_allowed_on_slot(doctor_index, slot, self._scenario):
                return False
        return True

    def _has_global_max_one_per_day_rule(self) -> bool:
        """
        Zjistí, zda scénář obsahuje globální zákaz dvou směn v jednom dni pro všechny lékaře.

        :return: True, pokud globální pravidlo existuje, jinak False.
        """
        for rule in self._rules:
            definition = rule.to_dictionary()
            if definition.get("type") == RULE_MAX_ONE_PER_DAY and definition.get("doctor_name") is None:
                return True
        return False

    def check_feasibility(self) -> tuple:
        """
        Provede rychlou předběžnou kontrolu, zda není scénář zjevně neřešitelný.

        :return: Dvojice (je_proveditelny: bool, zprava: str).
        """
        for slot_index in range(len(self._slots)):
            slot = self._slots[slot_index]
            candidates = self._allowed_doctors_per_slot[slot_index]
            if len(candidates) < slot.required_doctors_count:
                return (
                    False,
                    f"{slot}: vyžadováno {slot.required_doctors_count} lékařů, "
                    f"dostupných pouze {len(candidates)}.",
                )
            candidate_objects = [self._doctors[index] for index in candidates]
            if not slot.are_qualifications_satisfied(candidate_objects):
                return (
                    False,
                    f"{slot}: dostupní lékaři nesplňují požadované atestace směny.",
                )

        if self._has_global_max_one_per_day_rule():
            for day_index in range(self._scenario.total_days):
                day_slot_index = day_index * 2
                night_slot_index = day_slot_index + 1
                day_slot = self._slots[day_slot_index]
                night_slot = self._slots[night_slot_index]
                needed_daily = day_slot.required_doctors_count + night_slot.required_doctors_count
                available_union = set(self._allowed_doctors_per_slot[day_slot_index]).union(
                    set(self._allowed_doctors_per_slot[night_slot_index])
                )
                if len(available_union) < needed_daily:
                    return (
                        False,
                        f"Den {day_index + 1} ({day_slot.weekday_name()}): potřeba {needed_daily} "
                        f"různých lékařů na denní a noční směnu, k dispozici pouze {len(available_union)}.",
                    )

        return True, "Předběžná kontrola kapacity a atestací proběhla úspěšně."

    def _order_candidates_for_slot(self, slot_index: int, shift_counts: list) -> list:
        """
        Seřadí dostupné lékaře pro směnu podle dosavadního vytížení a měkké preference typu směny.

        :param slot_index: Index obsazované směny.
        :param shift_counts: Počty dosud přiřazených směn jednotlivým lékařům.
        :return: Seřazený seznam indexů kandidátních lékařů.
        """
        slot = self._slots[slot_index]
        candidates = self._allowed_doctors_per_slot[slot_index]
        return sorted(
            candidates,
            key=lambda doctor_index: (
                shift_counts[doctor_index],
                0 if self._doctors[doctor_index].prefers_shift(slot.shift_type) else 1,
                doctor_index,
            ),
        )

    def _is_slot_assignment_valid(self, assignments: list, slot_index: int) -> bool:
        """
        Ověří kvalifikační požadavky směny i všechna pravidla pro právě přidané obsazení směny.

        :param assignments: Dosud sestavená část rozpisu až po slot_index.
        :param slot_index: Index právě obsazené směny.
        :return: True, pokud jsou atestace i všechna pravidla splněna.
        """
        slot = self._slots[slot_index]
        if slot.has_qualification_requirements:
            assigned_objects = [self._doctors[index] for index in assignments[slot_index]]
            if not slot.are_qualifications_satisfied(assigned_objects):
                return False
        for rule in self._rules:
            if not rule.is_partial_valid(assignments, slot_index, self._scenario):
                return False
        return True

    def _is_full_schedule_valid(self, assignments: list) -> bool:
        """
        Provede závěrečné ověření kompletního rozpisu vůči všem pravidlům scénáře.

        :param assignments: Kompletní seznam obsazení všech směn.
        :return: True, pokud kompletní rozpis splňuje všechna pravidla.
        """
        for rule in self._rules:
            if not rule.is_complete_valid(assignments, self._scenario):
                return False
        return True

    def generate_prefixes(self, target_prefix_count: int, max_depth=None) -> tuple:
        """
        Rozvětví počáteční směny do šířky na disjunktní prefixy pro paralelní procesy.

        :param target_prefix_count: Cílový minimální počet nezávislých prefixových úloh.
        :param max_depth: Volitelná maximální hloubka rozvětvení směn.
        :return: Trojice (seznam_prefixu, index_nasledujici_smeny, pocet_navstivenych_uzlu).
        """
        is_feasible, unused_reason = self.check_feasibility()
        if not is_feasible:
            return [], 0, 0

        prefixes = [[]]
        current_slot_index = 0
        visited_nodes = 0
        total_slots = len(self._slots)
        depth_limit = total_slots if max_depth is None else min(total_slots, max_depth)

        while (
            current_slot_index < depth_limit
            and len(prefixes) > 0
            and len(prefixes) < target_prefix_count
        ):
            next_prefixes = []
            slot = self._slots[current_slot_index]
            for prefix in prefixes:
                shift_counts = self._count_shifts(prefix)
                ordered_candidates = self._order_candidates_for_slot(current_slot_index, shift_counts)
                for combination in generate_combinations(ordered_candidates, slot.required_doctors_count):
                    visited_nodes += 1
                    normalized_combination = tuple(sorted(combination))
                    candidate_prefix = prefix + [normalized_combination]
                    if self._is_slot_assignment_valid(candidate_prefix, current_slot_index):
                        next_prefixes.append(candidate_prefix)
            prefixes = next_prefixes
            current_slot_index += 1

        return prefixes, current_slot_index, visited_nodes

    def _count_shifts(self, partial_assignments: list) -> list:
        """
        Spočítá dosud přiřazené směny jednotlivých lékařů v částečném rozpisu.

        :param partial_assignments: Seznam obsazení dosud vyplněných směn.
        :return: Seznam počtů směn pro každého lékaře podle jeho indexu.
        """
        counts = [0] * len(self._doctors)
        for slot_doctors in partial_assignments:
            for doctor_index in slot_doctors:
                counts[doctor_index] += 1
        return counts

    def search_from_prefix(
        self,
        prefix_assignments: list,
        start_slot_index: int,
        on_solution,
        should_stop=None,
        on_node_visited=None,
    ) -> int:
        """
        Prohledá do hloubky podstrom stavového prostoru začínající zadaným prefixem.

        :param prefix_assignments: Počáteční platné obsazení směn 0 až start_slot_index - 1.
        :param start_slot_index: Index první neobsazené směny, od níž prohledávání pokračuje.
        :param on_solution: Callback volaný se seznamem assignments při nalezení platného rozpisu.
        :param should_stop: Volitelná bezparametrická funkce vracející True při požadavku na zastavení.
        :param on_node_visited: Volitelný bezparametrický callback volaný při návštěvě uzlu.
        :return: Počet navštívených uzlů v tomto podstromu.
        """
        assignments = list(prefix_assignments)
        shift_counts = self._count_shifts(assignments)
        total_slots = len(self._slots)
        visited_counter = [0]

        if start_slot_index >= total_slots:
            if self._is_full_schedule_valid(assignments):
                on_solution(assignments)
            return 0

        def backtrack(slot_index: int):
            """
            Vnitřní rekurzivní procedura prohledávání stavového prostoru s návratem.

            :param slot_index: Index právě obsazované směny.
            """
            if should_stop is not None and should_stop():
                return

            slot = self._slots[slot_index]
            ordered_candidates = self._order_candidates_for_slot(slot_index, shift_counts)

            for combination in generate_combinations(ordered_candidates, slot.required_doctors_count):
                if should_stop is not None and should_stop():
                    return

                visited_counter[0] += 1
                if on_node_visited is not None:
                    on_node_visited()

                normalized_combination = tuple(sorted(combination))
                assignments.append(normalized_combination)

                if self._is_slot_assignment_valid(assignments, slot_index):
                    for doctor_index in normalized_combination:
                        shift_counts[doctor_index] += 1

                    if slot_index + 1 == total_slots:
                        if self._is_full_schedule_valid(assignments):
                            on_solution(assignments)
                    else:
                        backtrack(slot_index + 1)

                    for doctor_index in normalized_combination:
                        shift_counts[doctor_index] -= 1

                assignments.pop()

        backtrack(start_slot_index)
        return visited_counter[0]

    def solve(self, limit_count=None, max_stored_schedules: int = 100) -> tuple:
        """
        Spustí kompletní sekvenční vyhledávání přípustných rozpisů pro aktuální scénář.

        :param limit_count: Maximální počet hledaných rozpisů nebo None pro vyhledání všech.
        :param max_stored_schedules: Maximální počet plných instancí Schedule držených v paměti.
        :return: Trojice (uložené_rozpisy, celkový_počet_nalezených, počet_navštívených_uzlů).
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
            """
            Započítá nalezené řešení a uloží jej do paměti, pokud nebyla naplněna kapacita.

            :param valid_assignments: Platné přiřazení lékařů na všechny směny.
            """
            if limit_count is not None and found_counter[0] >= limit_count:
                return
            found_counter[0] += 1
            if len(stored_schedules) < max_stored_schedules:
                stored_schedules.append(Schedule(valid_assignments))

        def reached_limit() -> bool:
            """
            Zjistí, zda již bylo dosaženo požadovaného limitu řešení.

            :return: True po dosažení limit_count, jinak False.
            """
            return limit_count is not None and found_counter[0] >= limit_count

        visited_nodes = self.search_from_prefix(
            prefix_assignments=[],
            start_slot_index=0,
            on_solution=collect_solution,
            should_stop=reached_limit,
        )
        return stored_schedules, found_counter[0], visited_nodes
