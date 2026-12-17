"""Rozhraní SchedulingRuleInterface, 6 pravidel plánování a tovární funkce create_rule."""

from src.model import HospitalScenario, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT


class SchedulingRuleInterface:
    """Rozhraní společné pro všechna pravidla plánování směn."""

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří, zda daný lékař vůbec smí nastoupit na zadanou směnu."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří, zda částečný rozpis po obsazení směny slot_index splňuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class MaxOneShiftPerDayRule(SchedulingRuleInterface):
    """Zakazuje, aby lékař sloužil denní i noční směnu v tentýž den."""

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená platnost pro všechny)."""
        self.doctor_name = doctor_name

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Staticky nezakazuje žádnou jednotlivou směnu."""
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na noční směně ověří, že lékař nesloužil denní směnu téhož dne."""
        if scenario.slot_type(slot_index) != SHIFT_NIGHT:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                return False
        return True


class RestAfterNightShiftRule(SchedulingRuleInterface):
    """Zakazuje nástup na denní směnu hned po předchozí noční směně."""

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená platnost pro všechny)."""
        self.doctor_name = doctor_name

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Staticky nezakazuje žádnou jednotlivou směnu."""
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na denní směně od 2. dne ověří, že lékař nesloužil předchozí noc."""
        if scenario.slot_type(slot_index) != SHIFT_DAY or slot_index == 0:
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                return False
        return True


class MaxConsecutiveRule(SchedulingRuleInterface):
    """Omezuje počet po sobě jdoucích nočních směn, denních směn nebo pracovních dnů."""

    def __init__(self, max_consecutive: int, mode: str = "WORKING_DAYS", doctor_name=None):
        """Uloží maximální délku řady, sledovaný režim a volitelné jméno lékaře."""
        self.max_consecutive = max_consecutive
        self.mode = mode
        self.doctor_name = doctor_name

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Staticky nezakazuje žádnou jednotlivou směnu."""
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Spočítá směrem zpět délku nepřerušené řady a porovná ji s limitem."""
        shift_type = scenario.slot_type(slot_index)
        if (self.mode == "NIGHT_SHIFTS" and shift_type != SHIFT_NIGHT) or (self.mode == "DAY_SHIFTS" and shift_type != SHIFT_DAY):
            return True
        target = scenario.get_doctor_index(self.doctor_name) if self.doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if target is not None and doctor_index != target:
                continue
            streak = 0
            day_cursor = scenario.slot_day(slot_index)
            while day_cursor >= 0:
                day_slot = day_cursor * 2
                worked_day = day_slot <= slot_index and doctor_index in assignments[day_slot]
                worked_night = day_slot + 1 <= slot_index and doctor_index in assignments[day_slot + 1]
                if self.mode == "DAY_SHIFTS":
                    worked = worked_day
                elif self.mode == "NIGHT_SHIFTS":
                    worked = worked_night
                else:
                    worked = worked_day or worked_night
                if not worked:
                    break
                streak += 1
                if streak > self.max_consecutive:
                    return False
                day_cursor -= 1
        return True


class DoctorAvailabilityRule(SchedulingRuleInterface):
    """Omezuje dovolenou, zakázané dny v týdnu s výjimkami a povolený typ směny."""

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

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Vrátí False, pokud lékař na tuto směnu nastoupit nesmí."""
        if doctor_index != scenario.get_doctor_index(self.doctor_name):
            return True
        day_index = scenario.slot_day(slot_index)
        if day_index < self.from_day or (self.to_day is not None and day_index > self.to_day):
            return True
        if day_index in self.forbidden_days:
            return False
        if scenario.slot_weekday(slot_index) in self.forbidden_weekdays and day_index not in self.exception_days:
            return False
        return self.allowed_shift_type == SHIFT_ANY or scenario.slot_type(slot_index) == self.allowed_shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Statická dostupnost je již ošetřena předem při výběru kandidátů."""
        return True


class ShiftCountLimitRule(SchedulingRuleInterface):
    """Omezuje minimální a maximální počet směn za týden nebo za celé období."""

    def __init__(self, doctor_name=None, scope: str = "TOTAL", shift_type: str = SHIFT_ANY,
                 min_shifts: int = 0, max_shifts=None):
        """Uloží rozsah (TOTAL/PER_WEEK), filtr typu směn a meze min/max."""
        self.doctor_name = doctor_name
        self.scope = scope
        self.shift_type = shift_type.upper()
        self.min_shifts = min_shifts
        self.max_shifts = max_shifts

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Staticky nezakazuje žádnou jednotlivou směnu."""
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří nepřekročení maxima a dosažitelnost minima v aktuálním okně."""
        if self.scope == "TOTAL":
            window_start = 0
            window_end = scenario.total_slots - 1
        else:
            week_start = (scenario.slot_day(slot_index) // 7) * 7
            window_start = week_start * 2
            window_end = min(week_start + 6, scenario.total_days - 1) * 2 + 1

        checked = [scenario.get_doctor_index(self.doctor_name)] if self.doctor_name is not None else list(range(len(scenario.doctors)))
        remaining = 0
        if self.min_shifts > 0:
            for future_index in range(slot_index + 1, window_end + 1):
                if self.shift_type == SHIFT_ANY or scenario.slot_type(future_index) == self.shift_type:
                    remaining += 1

        for doctor_index in checked:
            assigned_count = 0
            for past_index in range(window_start, slot_index + 1):
                if (self.shift_type == SHIFT_ANY or scenario.slot_type(past_index) == self.shift_type) and doctor_index in assignments[past_index]:
                    assigned_count += 1
            if self.max_shifts is not None and assigned_count > self.max_shifts:
                return False
            if assigned_count + remaining < self.min_shifts:
                return False
        return True


class DoctorPairRule(SchedulingRuleInterface):
    """Zákaz společné směny dvou lékařů nebo povinný dohled kolegou."""

    def __init__(self, mode: str, primary_doctor: str, related_doctors: list, active_weekdays=None):
        """Uloží typ vztahu, primárního lékaře, seznam kolegů a dny platnosti."""
        self.mode = mode
        self.primary_doctor = primary_doctor
        self.related_doctors = list(related_doctors)
        self.active_weekdays = set(range(7)) if active_weekdays is None else set(active_weekdays)

    def is_doctor_allowed(self, doctor_index: int, slot_index: int, scenario: HospitalScenario) -> bool:
        """Lékař vyžadující partnera nemůže na směnu pro jednoho lékaře."""
        if self.mode == "REQUIRES_PARTNER" and scenario.slot_weekday(slot_index) in self.active_weekdays:
            if doctor_index == scenario.get_doctor_index(self.primary_doctor) and scenario.required_doctors(slot_index) < 2:
                return False
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Zkontroluje přítomnost či nepřítomnost souvisejících lékařů na směně."""
        if scenario.slot_weekday(slot_index) not in self.active_weekdays:
            return True
        assigned = assignments[slot_index]
        if scenario.get_doctor_index(self.primary_doctor) not in assigned:
            return True
        partner_present = False
        for partner_name in self.related_doctors:
            if scenario.get_doctor_index(partner_name) in assigned:
                partner_present = True
                break
        return (not partner_present) if self.mode == "FORBIDDEN_TOGETHER" else partner_present


def create_rule(rule_data: dict) -> SchedulingRuleInterface:
    """Tovární funkce (Factory Method), která z JSON slovníku vytvoří objekt pravidla."""
    rule_type = str(rule_data.get("type", "")).strip().upper()
    if rule_type == "MAX_ONE_SHIFT_PER_DAY":
        return MaxOneShiftPerDayRule(rule_data.get("doctor_name"))
    if rule_type == "REST_AFTER_NIGHT":
        return RestAfterNightShiftRule(rule_data.get("doctor_name"))
    if rule_type == "MAX_CONSECUTIVE":
        return MaxConsecutiveRule(rule_data["max_consecutive"], rule_data.get("mode", "WORKING_DAYS"), rule_data.get("doctor_name"))
    if rule_type == "DOCTOR_AVAILABILITY":
        return DoctorAvailabilityRule(
            rule_data["doctor_name"], rule_data.get("forbidden_days"), rule_data.get("forbidden_weekdays"),
            rule_data.get("exception_days"), rule_data.get("allowed_shift_type", SHIFT_ANY),
            rule_data.get("from_day", 0), rule_data.get("to_day"),
        )
    if rule_type == "SHIFT_COUNT_LIMIT":
        return ShiftCountLimitRule(
            rule_data.get("doctor_name"), rule_data.get("scope", "TOTAL"),
            rule_data.get("shift_type", SHIFT_ANY), rule_data.get("min_shifts", 0), rule_data.get("max_shifts"),
        )
    if rule_type == "DOCTOR_PAIR":
        return DoctorPairRule(rule_data["mode"], rule_data["primary_doctor"], rule_data["related_doctors"], rule_data.get("active_weekdays"))
    raise ValueError(f"Neznámý typ pravidla: {rule_type}")
