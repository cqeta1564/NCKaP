"""Rozhraní SchedulingRuleInterface, 6 skládatelných pravidel a továrna RuleFactory."""

from src.model import HospitalScenario, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT, ShiftSlot

RULE_MAX_ONE_PER_DAY = "MAX_ONE_SHIFT_PER_DAY"
RULE_REST_AFTER_NIGHT = "REST_AFTER_NIGHT"
RULE_MAX_CONSECUTIVE = "MAX_CONSECUTIVE"
RULE_DOCTOR_AVAILABILITY = "DOCTOR_AVAILABILITY"
RULE_SHIFT_COUNT_LIMIT = "SHIFT_COUNT_LIMIT"
RULE_DOCTOR_PAIR = "DOCTOR_PAIR"

CONSECUTIVE_NIGHT_SHIFTS = "NIGHT_SHIFTS"
CONSECUTIVE_DAY_SHIFTS = "DAY_SHIFTS"
CONSECUTIVE_WORKING_DAYS = "WORKING_DAYS"
SCOPE_TOTAL = "TOTAL"
SCOPE_PER_WEEK = "PER_WEEK"
PAIR_FORBIDDEN_TOGETHER = "FORBIDDEN_TOGETHER"
PAIR_REQUIRES_PARTNER = "REQUIRES_PARTNER"


class SchedulingRuleInterface:
    """Rozhraní (Interface) společné pro všechna pravidla plánování směn."""

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ověří statickou přípustnost jednoho lékaře na konkrétní směnu."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří platnost částečného rozpisu po obsazení směny slot_index."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří platnost kompletního rozpisu."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class BaseRule(SchedulingRuleInterface):
    """Společný základ pravidel s výchozí statickou a celkovou kontrolou."""

    rule_type = ""

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Výchozí pravidlo staticky nevylučuje žádnou samostatnou směnu."""
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří kompletní rozpis postupnou kontrolou všech směn."""
        return all(self.is_partial_valid(assignments, index, scenario) for index in range(len(assignments)))


class MaxOneShiftPerDayRule(BaseRule):
    """Zakazuje, aby lékař sloužil denní i noční směnu v tentýž den."""

    rule_type = RULE_MAX_ONE_PER_DAY

    def __init__(self, doctor_name=None):
        """Inicializuje pravidlo pro konkrétního lékaře nebo pro všechny (None)."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na noční směně zkontroluje, že lékař nesloužil denní směnu téhož dne."""
        if scenario.shift_slots[slot_index].shift_type != SHIFT_NIGHT:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name else None
        return not any(
            (target is None or index == target) and index in assignments[slot_index - 1]
            for index in assignments[slot_index]
        )


class RestAfterNightShiftRule(BaseRule):
    """Zakazuje nástup na denní směnu ihned po předchozí noční směně."""

    rule_type = RULE_REST_AFTER_NIGHT

    def __init__(self, doctor_name=None):
        """Inicializuje pravidlo odpočinku po noční směně."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na denní směně od 2. dne zkontroluje, že lékař nesloužil předchozí noc."""
        slot = scenario.shift_slots[slot_index]
        if slot.shift_type != SHIFT_DAY or slot.day_index == 0:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name else None
        return not any(
            (target is None or index == target) and index in assignments[slot_index - 1]
            for index in assignments[slot_index]
        )


class MaxConsecutiveRule(BaseRule):
    """Omezuje počet po sobě jdoucích nočních směn, denních směn nebo pracovních dnů."""

    rule_type = RULE_MAX_CONSECUTIVE

    def __init__(self, max_consecutive: int, mode: str = CONSECUTIVE_WORKING_DAYS, doctor_name=None):
        """Inicializuje limit délky souvislé řady."""
        self.max_consecutive = max_consecutive
        self.mode = mode
        self.doctor_name = doctor_name

    def _worked_day(self, doctor_index: int, day_index: int, assignments: list, max_slot: int) -> bool:
        """Zjistí, zda se daný den započítává lékaři do sledované řady."""
        day_slot = day_index * 2
        worked_day = day_slot <= max_slot and doctor_index in assignments[day_slot]
        worked_night = day_slot + 1 <= max_slot and doctor_index in assignments[day_slot + 1]
        if self.mode == CONSECUTIVE_DAY_SHIFTS:
            return worked_day
        if self.mode == CONSECUTIVE_NIGHT_SHIFTS:
            return worked_night
        return worked_day or worked_night

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří směrem zpět od aktuálního dne, že souvislá řada nepřekročila limit."""
        slot = scenario.shift_slots[slot_index]
        if (self.mode == CONSECUTIVE_NIGHT_SHIFTS and slot.shift_type != SHIFT_NIGHT) or (
            self.mode == CONSECUTIVE_DAY_SHIFTS and slot.shift_type != SHIFT_DAY
        ):
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name else None
        for doctor_index in assignments[slot_index]:
            if target is not None and doctor_index != target:
                continue
            streak = 0
            day_cursor = slot.day_index
            while day_cursor >= 0 and self._worked_day(doctor_index, day_cursor, assignments, slot_index):
                streak += 1
                if streak > self.max_consecutive:
                    return False
                day_cursor -= 1
        return True


class DoctorAvailabilityRule(BaseRule):
    """Omezuje dostupnost lékaře podle dnů, dnů v týdnu, výjimek, směny a období."""

    rule_type = RULE_DOCTOR_AVAILABILITY

    def __init__(self, doctor_name: str, forbidden_days=None, forbidden_weekdays=None,
                 exception_days=None, allowed_shift_type: str = SHIFT_ANY, from_day: int = 0, to_day=None):
        """Inicializuje pravidlo dostupnosti konkrétního lékaře."""
        self.doctor_name = doctor_name
        self.forbidden_days = set(forbidden_days or [])
        self.forbidden_weekdays = set(forbidden_weekdays or [])
        self.exception_days = set(exception_days or [])
        self.allowed_shift_type = allowed_shift_type.upper()
        self.from_day = from_day
        self.to_day = to_day

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ověří, zda daný lékař smí na tuto směnu nastoupit."""
        if doctor_index != scenario.get_doctor_index(self.doctor_name):
            return True
        if slot.day_index < self.from_day or (self.to_day is not None and slot.day_index > self.to_day):
            return True
        if slot.day_index in self.forbidden_days:
            return False
        if slot.weekday in self.forbidden_weekdays and slot.day_index not in self.exception_days:
            return False
        return self.allowed_shift_type == SHIFT_ANY or slot.shift_type == self.allowed_shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří dostupnost všech lékařů na aktuálně obsazené směně."""
        slot = scenario.shift_slots[slot_index]
        return all(self.is_doctor_allowed_on_slot(index, slot, scenario) for index in assignments[slot_index])


class ShiftCountLimitRule(BaseRule):
    """Omezuje minimální a maximální počet směn za týden nebo za celé období."""

    rule_type = RULE_SHIFT_COUNT_LIMIT

    def __init__(self, doctor_name=None, scope: str = SCOPE_TOTAL, shift_type: str = SHIFT_ANY,
                 min_shifts: int = 0, max_shifts=None):
        """Inicializuje limit počtu směn."""
        self.doctor_name = doctor_name
        self.scope = scope
        self.shift_type = shift_type.upper()
        self.min_shifts = min_shifts
        self.max_shifts = max_shifts

    def _matches(self, slot: ShiftSlot) -> bool:
        """Zjistí, zda směna odpovídá filtrovanému typu."""
        return self.shift_type == SHIFT_ANY or slot.shift_type == self.shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří nepřekročení maxima i dosažitelnost minima v aktuálním okně."""
        day_index = scenario.shift_slots[slot_index].day_index
        if self.scope == SCOPE_TOTAL:
            window_start, window_end = 0, len(scenario.shift_slots) - 1
        else:
            week_start = (day_index // 7) * 7
            window_start, window_end = week_start * 2, min(week_start + 6, scenario.total_days - 1) * 2 + 1

        checked = [scenario.get_doctor_index(self.doctor_name)] if self.doctor_name else list(range(len(scenario.doctors)))
        if self.doctor_name and self.min_shifts == 0 and checked[0] not in assignments[slot_index]:
            return True

        remaining = sum(
            1 for future_index in range(slot_index + 1, window_end + 1)
            if scenario.shift_slots[future_index].required_doctors_count > 0 and self._matches(scenario.shift_slots[future_index])
        ) if self.min_shifts > 0 else 0

        for doctor_index in checked:
            assigned = sum(
                1 for past_index in range(window_start, slot_index + 1)
                if self._matches(scenario.shift_slots[past_index]) and doctor_index in assignments[past_index]
            )
            if (self.max_shifts is not None and assigned > self.max_shifts) or assigned + remaining < self.min_shifts:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří limity na konci období nebo každého týdne."""
        if self.scope == SCOPE_TOTAL:
            return self.is_partial_valid(assignments, len(assignments) - 1, scenario)
        return all(
            self.is_partial_valid(assignments, min(week + 6, scenario.total_days - 1) * 2 + 1, scenario)
            for week in range(0, scenario.total_days, 7)
        )


class DoctorPairRule(BaseRule):
    """Zákaz společné služby dvou lékařů nebo povinný odborný dohled kolegou."""

    rule_type = RULE_DOCTOR_PAIR

    def __init__(self, mode: str, primary_doctor: str, related_doctors: list, active_weekdays=None):
        """Inicializuje párový vztah mezi lékaři."""
        self.mode = mode
        self.primary_doctor = primary_doctor
        self.related_doctors = list(related_doctors)
        self.active_weekdays = set(range(7)) if active_weekdays is None else set(active_weekdays)

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Zakáže lékaře vyžadujícího partnera na směně určené jen pro jednoho lékaře."""
        if self.mode == PAIR_REQUIRES_PARTNER and slot.weekday in self.active_weekdays:
            if doctor_index == scenario.get_doctor_index(self.primary_doctor) and slot.required_doctors_count < 2:
                return False
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří přítomnost či nepřítomnost kolegů na právě obsazené směně."""
        if scenario.shift_slots[slot_index].weekday not in self.active_weekdays:
            return True
        assigned = assignments[slot_index]
        if scenario.get_doctor_index(self.primary_doctor) not in assigned:
            return True
        partner_present = any(scenario.get_doctor_index(name) in assigned for name in self.related_doctors)
        return (not partner_present) if self.mode == PAIR_FORBIDDEN_TOGETHER else partner_present


class RuleFactory:
    """Továrna (Factory Method) vytvářející pravidla z JSON konfigurace."""

    @staticmethod
    def create_rule(rule_data: dict) -> SchedulingRuleInterface:
        """Vytvoří instanci pravidla podle klíče type."""
        rule_type = str(rule_data.get("type", "")).strip().upper()
        if rule_type == RULE_MAX_ONE_PER_DAY:
            return MaxOneShiftPerDayRule(rule_data.get("doctor_name"))
        if rule_type == RULE_REST_AFTER_NIGHT:
            return RestAfterNightShiftRule(rule_data.get("doctor_name"))
        if rule_type == RULE_MAX_CONSECUTIVE:
            return MaxConsecutiveRule(rule_data["max_consecutive"], rule_data.get("mode", CONSECUTIVE_WORKING_DAYS), rule_data.get("doctor_name"))
        if rule_type == RULE_DOCTOR_AVAILABILITY:
            return DoctorAvailabilityRule(
                rule_data["doctor_name"], rule_data.get("forbidden_days"), rule_data.get("forbidden_weekdays"),
                rule_data.get("exception_days"), rule_data.get("allowed_shift_type", SHIFT_ANY),
                rule_data.get("from_day", 0), rule_data.get("to_day"),
            )
        if rule_type == RULE_SHIFT_COUNT_LIMIT:
            return ShiftCountLimitRule(
                rule_data.get("doctor_name"), rule_data.get("scope", SCOPE_TOTAL),
                rule_data.get("shift_type", SHIFT_ANY), rule_data.get("min_shifts", 0), rule_data.get("max_shifts"),
            )
        if rule_type == RULE_DOCTOR_PAIR:
            return DoctorPairRule(rule_data["mode"], rule_data["primary_doctor"], rule_data["related_doctors"], rule_data.get("active_weekdays"))
        raise ValueError(f"Neznámý typ pravidla: {rule_type}.")
