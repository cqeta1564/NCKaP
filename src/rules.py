"""Rozhraní SchedulingRuleInterface, 6 jednoduchých pravidel a továrna RuleFactory."""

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
    """Rozhraní, které musí splnit každé pravidlo plánování."""

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ověří, zda daný lékař smí nastoupit na tuto směnu."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří, zda částečný rozpis po obsazení směny slot_index neporušuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří, zda kompletní rozpis splňuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class BaseRule(SchedulingRuleInterface):
    """Základní třída pravidel s výchozí implementací dvou společných metod."""

    rule_type = ""

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ve výchozím stavu může lékař na každou směnu."""
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Projde všechny směny rozpisu a ověří každou přes is_partial_valid."""
        for slot_index in range(len(assignments)):
            if not self.is_partial_valid(assignments, slot_index, scenario):
                return False
        return True


class MaxOneShiftPerDayRule(BaseRule):
    """Lékař nesmí sloužit denní i noční směnu v tentýž den."""

    rule_type = RULE_MAX_ONE_PER_DAY

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená platnost pro všechny)."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """U noční směny zkontroluje, že nikdo z lékařů nesloužil ranní směnu téhož dne."""
        if scenario.shift_slots[slot_index].shift_type != SHIFT_NIGHT:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
        day_doctors = assignments[slot_index - 1]
        for doctor_index in assignments[slot_index]:
            if target is not None and doctor_index != target:
                continue
            if doctor_index in day_doctors:
                return False
        return True


class RestAfterNightShiftRule(BaseRule):
    """Po noční směně nesmí lékař následující ráno nastoupit na denní směnu."""

    rule_type = RULE_REST_AFTER_NIGHT

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená platnost pro všechny)."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """U denní směny od 2. dne zkontroluje, že lékař nesloužil předchozí noc."""
        slot = scenario.shift_slots[slot_index]
        if slot.shift_type != SHIFT_DAY or slot.day_index == 0:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
        previous_night = assignments[slot_index - 1]
        for doctor_index in assignments[slot_index]:
            if target is not None and doctor_index != target:
                continue
            if doctor_index in previous_night:
                return False
        return True


class MaxConsecutiveRule(BaseRule):
    """Omezuje počet po sobě jdoucích nočních směn, denních směn nebo pracovních dnů."""

    rule_type = RULE_MAX_CONSECUTIVE

    def __init__(self, max_consecutive: int, mode: str = CONSECUTIVE_WORKING_DAYS, doctor_name=None):
        """Uloží maximální délku řady, sledovaný režim a volitelné jméno lékaře."""
        self.max_consecutive = max_consecutive
        self.mode = mode
        self.doctor_name = doctor_name

    def _worked_day(self, doctor_index: int, day_index: int, assignments: list, max_slot: int) -> bool:
        """Zjistí, zda lékař v zadaný den pracoval podle zvoleného režimu."""
        day_slot = day_index * 2
        worked_day = day_slot <= max_slot and doctor_index in assignments[day_slot]
        worked_night = day_slot + 1 <= max_slot and doctor_index in assignments[day_slot + 1]
        if self.mode == CONSECUTIVE_DAY_SHIFTS:
            return worked_day
        if self.mode == CONSECUTIVE_NIGHT_SHIFTS:
            return worked_night
        return worked_day or worked_night

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Spočítá směrem zpět od aktuálního dne délku nepřerušené řady služeb."""
        slot = scenario.shift_slots[slot_index]
        if self.mode == CONSECUTIVE_NIGHT_SHIFTS and slot.shift_type != SHIFT_NIGHT:
            return True
        if self.mode == CONSECUTIVE_DAY_SHIFTS and slot.shift_type != SHIFT_DAY:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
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
    """Omezuje konkrétní dny (dovolená), dny v týdnu s výjimkami a povolený typ směny."""

    rule_type = RULE_DOCTOR_AVAILABILITY

    def __init__(self, doctor_name: str, forbidden_days=None, forbidden_weekdays=None,
                 exception_days=None, allowed_shift_type: str = SHIFT_ANY, from_day: int = 0, to_day=None):
        """Uloží pravidlo dostupnosti jednoho lékaře."""
        self.doctor_name = doctor_name
        self.forbidden_days = set(forbidden_days or [])
        self.forbidden_weekdays = set(forbidden_weekdays or [])
        self.exception_days = set(exception_days or [])
        self.allowed_shift_type = allowed_shift_type.upper()
        self.from_day = from_day
        self.to_day = to_day

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Vrátí False, pokud lékař na zadanou směnu nastoupit nesmí."""
        if doctor_index != scenario.get_doctor_index(self.doctor_name):
            return True
        if slot.day_index < self.from_day:
            return True
        if self.to_day is not None and slot.day_index > self.to_day:
            return True
        if slot.day_index in self.forbidden_days:
            return False
        if slot.weekday in self.forbidden_weekdays and slot.day_index not in self.exception_days:
            return False
        if self.allowed_shift_type != SHIFT_ANY and slot.shift_type != self.allowed_shift_type:
            return False
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Zkontroluje dostupnost všech lékařů přiřazených na aktuální směnu."""
        slot = scenario.shift_slots[slot_index]
        for doctor_index in assignments[slot_index]:
            if not self.is_doctor_allowed_on_slot(doctor_index, slot, scenario):
                return False
        return True


class ShiftCountLimitRule(BaseRule):
    """Omezuje minimální a maximální počet směn za týden nebo za celé období."""

    rule_type = RULE_SHIFT_COUNT_LIMIT

    def __init__(self, doctor_name=None, scope: str = SCOPE_TOTAL, shift_type: str = SHIFT_ANY,
                 min_shifts: int = 0, max_shifts=None):
        """Uloží rozsah (TOTAL/PER_WEEK), filtr typu směn a meze min/max."""
        self.doctor_name = doctor_name
        self.scope = scope
        self.shift_type = shift_type.upper()
        self.min_shifts = min_shifts
        self.max_shifts = max_shifts

    def _matches(self, slot: ShiftSlot) -> bool:
        """Zjistí, zda se tato směna započítává do limitu."""
        return self.shift_type == SHIFT_ANY or slot.shift_type == self.shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří nepřekročení maxima a zda ještě zbývá dost směn na splnění minima."""
        day_index = scenario.shift_slots[slot_index].day_index
        if self.scope == SCOPE_TOTAL:
            window_start = 0
            window_end = len(scenario.shift_slots) - 1
        else:
            week_start = (day_index // 7) * 7
            window_start = week_start * 2
            window_end = min(week_start + 6, scenario.total_days - 1) * 2 + 1

        if self.doctor_name is not None:
            checked_doctors = [scenario.get_doctor_index(self.doctor_name)]
            if self.min_shifts == 0 and checked_doctors[0] not in assignments[slot_index]:
                return True
        else:
            checked_doctors = list(range(len(scenario.doctors)))

        remaining_slots = 0
        if self.min_shifts > 0:
            for future_index in range(slot_index + 1, window_end + 1):
                slot = scenario.shift_slots[future_index]
                if slot.required_doctors_count > 0 and self._matches(slot):
                    remaining_slots += 1

        for doctor_index in checked_doctors:
            assigned_count = 0
            for past_index in range(window_start, slot_index + 1):
                if self._matches(scenario.shift_slots[past_index]) and doctor_index in assignments[past_index]:
                    assigned_count += 1
            if self.max_shifts is not None and assigned_count > self.max_shifts:
                return False
            if assigned_count + remaining_slots < self.min_shifts:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří splnění limitů na konci období nebo na konci každého týdne."""
        if self.scope == SCOPE_TOTAL:
            return self.is_partial_valid(assignments, len(assignments) - 1, scenario)
        for week_start in range(0, scenario.total_days, 7):
            end_slot = min(week_start + 6, scenario.total_days - 1) * 2 + 1
            if not self.is_partial_valid(assignments, end_slot, scenario):
                return False
        return True


class DoctorPairRule(BaseRule):
    """Zákaz společné směny lékařů nebo povinný dohled zkušenějšího kolegy."""

    rule_type = RULE_DOCTOR_PAIR

    def __init__(self, mode: str, primary_doctor: str, related_doctors: list, active_weekdays=None):
        """Uloží typ vztahu, hlavního lékaře, seznam kolegů a dny platnosti."""
        self.mode = mode
        self.primary_doctor = primary_doctor
        self.related_doctors = list(related_doctors)
        self.active_weekdays = set(range(7)) if active_weekdays is None else set(active_weekdays)

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Lékař vyžadující partnera nemůže sloužit sám na jednomístné směně."""
        if self.mode == PAIR_REQUIRES_PARTNER and slot.weekday in self.active_weekdays:
            if doctor_index == scenario.get_doctor_index(self.primary_doctor) and slot.required_doctors_count < 2:
                return False
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Zkontroluje přítomnost či nepřítomnost kolegů na právě obsazené směně."""
        if scenario.shift_slots[slot_index].weekday not in self.active_weekdays:
            return True
        assigned = assignments[slot_index]
        if scenario.get_doctor_index(self.primary_doctor) not in assigned:
            return True
        partner_present = False
        for partner_name in self.related_doctors:
            if scenario.get_doctor_index(partner_name) in assigned:
                partner_present = True
                break
        if self.mode == PAIR_FORBIDDEN_TOGETHER:
            return not partner_present
        return partner_present


class RuleFactory:
    """Továrna (Factory Method), která z JSON slovníku vytvoří správné pravidlo."""

    @staticmethod
    def create_rule(rule_data: dict) -> SchedulingRuleInterface:
        """Podle klíče type vrátí instanci konkrétní třídy pravidla."""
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
        raise ValueError(f"Neznámý typ pravidla: {rule_type}")
