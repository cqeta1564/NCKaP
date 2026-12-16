"""Modul obsahující konkrétní implementace pravidel plánování lékařských směn."""

from src.model.doctor import ALLOWED_SHIFT_PREFERENCES, SHIFT_ANY, SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario
from src.model.shift_slot import ShiftSlot, WEEKDAY_NAMES
from src.rules.rule_interface import SchedulingRuleInterface

RULE_MAX_ONE_PER_DAY = "MAX_ONE_SHIFT_PER_DAY"
RULE_REST_AFTER_NIGHT = "REST_AFTER_NIGHT"
RULE_MAX_CONSECUTIVE = "MAX_CONSECUTIVE"
RULE_DOCTOR_AVAILABILITY = "DOCTOR_AVAILABILITY"
RULE_SHIFT_COUNT_LIMIT = "SHIFT_COUNT_LIMIT"
RULE_DOCTOR_PAIR = "DOCTOR_PAIR"

CONSECUTIVE_NIGHT_SHIFTS = "NIGHT_SHIFTS"
CONSECUTIVE_DAY_SHIFTS = "DAY_SHIFTS"
CONSECUTIVE_WORKING_DAYS = "WORKING_DAYS"
ALLOWED_CONSECUTIVE_MODES = (CONSECUTIVE_NIGHT_SHIFTS, CONSECUTIVE_DAY_SHIFTS, CONSECUTIVE_WORKING_DAYS)

SCOPE_TOTAL = "TOTAL"
SCOPE_PER_WEEK = "PER_WEEK"
ALLOWED_LIMIT_SCOPES = (SCOPE_TOTAL, SCOPE_PER_WEEK)

PAIR_FORBIDDEN_TOGETHER = "FORBIDDEN_TOGETHER"
PAIR_REQUIRES_PARTNER = "REQUIRES_PARTNER"
ALLOWED_PAIR_MODES = (PAIR_FORBIDDEN_TOGETHER, PAIR_REQUIRES_PARTNER)


class BaseSchedulingRule(SchedulingRuleInterface):
    """Společný základ pravidel poskytující výchozí implementaci statické a celkové kontroly."""

    @staticmethod
    def _validate_optional_name(doctor_name):
        """Zvaliduje volitelné jméno lékaře a vrátí očištěný řetězec nebo None."""
        if doctor_name is None:
            return None
        if type(doctor_name) is not str or len(doctor_name.strip()) == 0:
            raise ValueError("Jméno lékaře v pravidle musí být neprázdný řetězec nebo None.")
        return doctor_name.strip()

    @staticmethod
    def _validate_int_set(values, minimum_value: int, maximum_value, field_name: str) -> set:
        """Zvaliduje kolekci celých čísel v rozsahu a vrátí množinu pro O(1) dotazy."""
        if values is None:
            return set()
        if type(values) not in (list, tuple, set):
            raise ValueError(f"Pole {field_name} musí být seznam, n-tice nebo množina.")
        result = set()
        for number in values:
            if type(number) is not int or number < minimum_value:
                raise ValueError(f"Neplatná hodnota v poli {field_name}: {number}.")
            if maximum_value is not None and number > maximum_value:
                raise ValueError(f"Hodnota mimo rozsah v poli {field_name}: {number}.")
            result.add(number)
        return result

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Výchozí statická kontrola nezakazuje žádnou samostatnou směnu."""
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří platnost kompletního rozpisu postupným ověřením všech směn."""
        for slot_index in range(len(assignments)):
            if not self.is_partial_valid(assignments, slot_index, scenario):
                return False
        return True


class MaxOneShiftPerDayRule(BaseSchedulingRule):
    """Zakazuje, aby lékař sloužil denní i noční směnu v tentýž kalendářní den."""

    def __init__(self, doctor_name=None):
        """Inicializuje pravidlo maximálně jedné směny za den."""
        self._doctor_name = self._validate_optional_name(doctor_name)

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na noční směně ověří, že žádný z přiřazených lékařů nesloužil ranní směnu téhož dne."""
        if scenario.get_slot(slot_index).shift_type != SHIFT_NIGHT:
            return True
        day_doctors = assignments[slot_index - 1]
        target_index = scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if (target_index is None or doctor_index == target_index) and doctor_index in day_doctors:
                return False
        return True

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci pravidla pro JSON."""
        return {"type": RULE_MAX_ONE_PER_DAY, "doctor_name": self._doctor_name}

    def describe(self) -> str:
        """Vrátí český popis pravidla."""
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        return f"{target} smí pracovat maximálně na jedné směně denně."


class RestAfterNightShiftRule(BaseSchedulingRule):
    """Zakazuje nástup lékaře na denní směnu bezprostředně po odsloužené noční směně."""

    def __init__(self, doctor_name=None):
        """Inicializuje pravidlo povinného odpočinku po noční směně."""
        self._doctor_name = self._validate_optional_name(doctor_name)

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Na denní směně od 2. dne ověří, že lékař nesloužil předchozí noc."""
        slot = scenario.get_slot(slot_index)
        if slot.shift_type != SHIFT_DAY or slot.day_index == 0:
            return True
        previous_night = assignments[slot_index - 1]
        target_index = scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if (target_index is None or doctor_index == target_index) and doctor_index in previous_night:
                return False
        return True

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci pravidla pro JSON."""
        return {"type": RULE_REST_AFTER_NIGHT, "doctor_name": self._doctor_name}

    def describe(self) -> str:
        """Vrátí český popis pravidla."""
        target = self._doctor_name if self._doctor_name is not None else "Žádný lékař"
        return f"{target}: po noční směně nesmí následující den nastoupit na denní směnu."


class MaxConsecutiveRule(BaseSchedulingRule):
    """Omezuje maximální počet po sobě jdoucích nočních směn, denních směn nebo pracovních dnů."""

    def __init__(self, max_consecutive: int, mode: str = CONSECUTIVE_WORKING_DAYS, doctor_name=None):
        """Inicializuje omezení délky souvislé řady služeb či pracovních dnů."""
        if type(max_consecutive) is not int or max_consecutive < 1:
            raise ValueError("Maximální počet po sobě jdoucích služeb musí být celé číslo alespoň 1.")
        if type(mode) is not str or mode.strip().upper() not in ALLOWED_CONSECUTIVE_MODES:
            raise ValueError(f"Nepovolený režim souvislé řady: {mode}.")
        self._max_consecutive = max_consecutive
        self._mode = mode.strip().upper()
        self._doctor_name = self._validate_optional_name(doctor_name)

    def _worked_on_day(self, doctor_index: int, day_index: int, assignments: list, max_slot: int) -> bool:
        """Zjistí, zda se daný den započítává lékaři do sledované souvislé řady."""
        day_slot = day_index * 2
        worked_day = day_slot <= max_slot and doctor_index in assignments[day_slot]
        worked_night = day_slot + 1 <= max_slot and doctor_index in assignments[day_slot + 1]
        if self._mode == CONSECUTIVE_DAY_SHIFTS:
            return worked_day
        if self._mode == CONSECUTIVE_NIGHT_SHIFTS:
            return worked_night
        return worked_day or worked_night

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Spočítá aktuální délku souvislé řady směrem zpět a porovná ji s povoleným limitem."""
        slot = scenario.get_slot(slot_index)
        if self._mode == CONSECUTIVE_NIGHT_SHIFTS and slot.shift_type != SHIFT_NIGHT:
            return True
        if self._mode == CONSECUTIVE_DAY_SHIFTS and slot.shift_type != SHIFT_DAY:
            return True
        target_index = scenario.get_doctor_index(self._doctor_name) if self._doctor_name is not None else None
        for doctor_index in assignments[slot_index]:
            if target_index is not None and doctor_index != target_index:
                continue
            streak = 0
            current_day = slot.day_index
            while current_day >= 0 and self._worked_on_day(doctor_index, current_day, assignments, slot_index):
                streak += 1
                if streak > self._max_consecutive:
                    return False
                current_day -= 1
        return True

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci pravidla pro JSON."""
        return {
            "type": RULE_MAX_CONSECUTIVE,
            "max_consecutive": self._max_consecutive,
            "mode": self._mode,
            "doctor_name": self._doctor_name,
        }

    def describe(self) -> str:
        """Vrátí český popis pravidla."""
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        labels = {
            CONSECUTIVE_NIGHT_SHIFTS: "nočních směn v řadě",
            CONSECUTIVE_DAY_SHIFTS: "denních směn v řadě",
            CONSECUTIVE_WORKING_DAYS: "pracovních dnů v řadě",
        }
        return f"{target}: maximálně {self._max_consecutive} {labels[self._mode]}."


class DoctorAvailabilityRule(BaseSchedulingRule):
    """Definuje individuální dostupnost lékaře (dovolená, dny v týdnu, výjimky, typ směny)."""

    def __init__(self, doctor_name: str, forbidden_days=None, forbidden_weekdays=None,
                 exception_days=None, allowed_shift_type: str = SHIFT_ANY, from_day: int = 0, to_day=None):
        """Inicializuje časově vymezené pravidlo dostupnosti konkrétního lékaře."""
        cleaned_name = self._validate_optional_name(doctor_name)
        if cleaned_name is None:
            raise ValueError("Pravidlo dostupnosti vyžaduje neprázdné jméno lékaře.")
        if type(allowed_shift_type) is not str or allowed_shift_type.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolený typ směny v dostupnosti: {allowed_shift_type}.")
        if type(from_day) is not int or from_day < 0:
            raise ValueError("Počáteční den platnosti musí být nezáporné celé číslo.")
        if to_day is not None and (type(to_day) is not int or to_day < from_day):
            raise ValueError("Koncový den platnosti musí být větší nebo roven from_day.")

        self._doctor_name = cleaned_name
        self._forbidden_days = self._validate_int_set(forbidden_days, 0, None, "forbidden_days")
        self._forbidden_weekdays = self._validate_int_set(forbidden_weekdays, 0, 6, "forbidden_weekdays")
        self._exception_days = self._validate_int_set(exception_days, 0, None, "exception_days")
        self._allowed_shift_type = allowed_shift_type.strip().upper()
        self._from_day = from_day
        self._to_day = to_day

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Ověří, zda daný lékař smí nastoupit na zadanou směnu podle své dostupnosti."""
        if doctor_index != scenario.get_doctor_index(self._doctor_name):
            return True
        if slot.day_index < self._from_day or (self._to_day is not None and slot.day_index > self._to_day):
            return True
        if slot.day_index in self._forbidden_days:
            return False
        if slot.weekday in self._forbidden_weekdays and slot.day_index not in self._exception_days:
            return False
        return self._allowed_shift_type == SHIFT_ANY or slot.shift_type == self._allowed_shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří dostupnost všech lékařů přiřazených na aktuálně obsazenou směnu."""
        slot = scenario.get_slot(slot_index)
        for doctor_index in assignments[slot_index]:
            if not self.is_doctor_allowed_on_slot(doctor_index, slot, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci pravidla dostupnosti pro JSON."""
        return {
            "type": RULE_DOCTOR_AVAILABILITY,
            "doctor_name": self._doctor_name,
            "forbidden_days": sorted(list(self._forbidden_days)),
            "forbidden_weekdays": sorted(list(self._forbidden_weekdays)),
            "exception_days": sorted(list(self._exception_days)),
            "allowed_shift_type": self._allowed_shift_type,
            "from_day": self._from_day,
            "to_day": self._to_day,
        }

    def describe(self) -> str:
        """Vrátí čitelný český popis omezení dostupnosti lékaře."""
        parts = [f"Dostupnost ({self._doctor_name})"]
        if len(self._forbidden_days) > 0:
            parts.append("volno dny: " + ", ".join([str(day + 1) for day in sorted(list(self._forbidden_days))]))
        if len(self._forbidden_weekdays) > 0:
            parts.append("nepracuje: " + ", ".join([WEEKDAY_NAMES[day] for day in sorted(list(self._forbidden_weekdays))]))
        if len(self._exception_days) > 0:
            parts.append("výjimka dny: " + ", ".join([str(day + 1) for day in sorted(list(self._exception_days))]))
        if self._allowed_shift_type != SHIFT_ANY:
            parts.append(f"pouze směny: {self._allowed_shift_type}")
        if self._from_day > 0 or self._to_day is not None:
            end_label = str(self._to_day + 1) if self._to_day is not None else "konec"
            parts.append(f"platnost dny {self._from_day + 1}..{end_label}")
        return " | ".join(parts)


class ShiftCountLimitRule(BaseSchedulingRule):
    """Omezuje minimální a maximální počet odsloužených směn za týden nebo celé období."""

    def __init__(self, doctor_name=None, scope: str = SCOPE_TOTAL, shift_type: str = SHIFT_ANY,
                 min_shifts: int = 0, max_shifts=None):
        """Inicializuje limit počtu směn s včasným ořezáváním větví."""
        self._doctor_name = self._validate_optional_name(doctor_name)
        if type(scope) is not str or scope.strip().upper() not in ALLOWED_LIMIT_SCOPES:
            raise ValueError(f"Nepovolený rozsah limitu směn: {scope}.")
        if type(shift_type) is not str or shift_type.strip().upper() not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolený typ směny v limitu: {shift_type}.")
        if type(min_shifts) is not int or min_shifts < 0:
            raise ValueError("Minimální počet směn musí být nezáporné celé číslo.")
        if max_shifts is not None and (type(max_shifts) is not int or max_shifts < min_shifts):
            raise ValueError("Maximální počet směn musí být větší nebo roven min_shifts.")
        self._scope = scope.strip().upper()
        self._shift_type = shift_type.strip().upper()
        self._min_shifts = min_shifts
        self._max_shifts = max_shifts

    def _slot_matches(self, slot: ShiftSlot) -> bool:
        """Zjistí, zda směna odpovídá sledovanému typu směn."""
        return self._shift_type == SHIFT_ANY or slot.shift_type == self._shift_type

    def _window_bounds(self, day_index: int, scenario: HospitalScenario) -> tuple:
        """Vrátí počáteční a koncový index směny pro aktuální týden nebo celé období."""
        if self._scope == SCOPE_TOTAL:
            return 0, scenario.total_days * 2 - 1
        week_start = (day_index // 7) * 7
        return week_start * 2, min(week_start + 6, scenario.total_days - 1) * 2 + 1

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Ověří nepřekročení maxima i dosažitelnost minima v aktuálním časovém okně."""
        window_start, window_end = self._window_bounds(scenario.get_slot(slot_index).day_index, scenario)
        if self._doctor_name is not None:
            target_index = scenario.get_doctor_index(self._doctor_name)
            if self._min_shifts == 0 and target_index not in assignments[slot_index]:
                return True
            checked_doctors = [target_index]
        else:
            checked_doctors = list(range(len(scenario.doctors)))

        remaining_slots = 0
        if self._min_shifts > 0:
            for future_index in range(slot_index + 1, window_end + 1):
                future_slot = scenario.get_slot(future_index)
                if future_slot.required_doctors_count > 0 and self._slot_matches(future_slot):
                    remaining_slots += 1

        for doctor_index in checked_doctors:
            assigned_count = 0
            for past_index in range(window_start, slot_index + 1):
                if self._slot_matches(scenario.get_slot(past_index)) and doctor_index in assignments[past_index]:
                    assigned_count += 1
            if self._max_shifts is not None and assigned_count > self._max_shifts:
                return False
            if assigned_count + remaining_slots < self._min_shifts:
                return False
        return True

    def is_complete_valid(self, assignments: list, scenario: HospitalScenario) -> bool:
        """Ověří dodržení minimálních a maximálních limitů směn v celém rozpisu."""
        if self._scope == SCOPE_TOTAL:
            return self.is_partial_valid(assignments, len(assignments) - 1, scenario)
        for week_start in range(0, scenario.total_days, 7):
            end_slot = min(week_start + 6, scenario.total_days - 1) * 2 + 1
            if not self.is_partial_valid(assignments, end_slot, scenario):
                return False
        return True

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci limitu směn pro JSON."""
        return {
            "type": RULE_SHIFT_COUNT_LIMIT,
            "doctor_name": self._doctor_name,
            "scope": self._scope,
            "shift_type": self._shift_type,
            "min_shifts": self._min_shifts,
            "max_shifts": self._max_shifts,
        }

    def describe(self) -> str:
        """Vrátí čitelný český popis limitu směn."""
        target = self._doctor_name if self._doctor_name is not None else "Každý lékař"
        scope_label = "za celé období" if self._scope == SCOPE_TOTAL else "každý týden"
        max_label = str(self._max_shifts) if self._max_shifts is not None else "neomezeno"
        return f"Limit směn ({target}, typ {self._shift_type}, {scope_label}): min {self._min_shifts}, max {max_label}."


class DoctorPairRule(BaseSchedulingRule):
    """Vyjadřuje vzájemnou vazbu lékařů na jedné směně (zákaz společné služby nebo nutný dohled)."""

    def __init__(self, mode: str, primary_doctor: str, related_doctors: list, active_weekdays=None):
        """Inicializuje párové pravidlo mezi primárním lékařem a skupinou kolegů."""
        if type(mode) is not str or mode.strip().upper() not in ALLOWED_PAIR_MODES:
            raise ValueError(f"Nepovolený režim párového pravidla: {mode}.")
        cleaned_primary = self._validate_optional_name(primary_doctor)
        if cleaned_primary is None:
            raise ValueError("Jméno primárního lékaře musí být neprázdný řetězec.")
        if type(related_doctors) not in (list, tuple, set) or len(related_doctors) == 0:
            raise ValueError("Seznam souvisejících lékařů nesmí být prázdný.")

        cleaned_related = []
        for partner_name in related_doctors:
            cleaned_partner = self._validate_optional_name(partner_name)
            if cleaned_partner is None or cleaned_partner == cleaned_primary:
                raise ValueError("Neplatné jméno souvisejícího lékaře v párovém pravidle.")
            cleaned_related.append(cleaned_partner)

        self._mode = mode.strip().upper()
        self._primary_doctor = cleaned_primary
        self._related_doctors = cleaned_related
        self._active_weekdays = (
            set(range(7)) if active_weekdays is None
            else self._validate_int_set(active_weekdays, 0, 6, "active_weekdays")
        )

    def is_doctor_allowed_on_slot(self, doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) -> bool:
        """Zakáže lékaře vyžadujícího dohled na směně určené pouze pro jednoho lékaře."""
        if self._mode != PAIR_REQUIRES_PARTNER or slot.weekday not in self._active_weekdays:
            return True
        if doctor_index == scenario.get_doctor_index(self._primary_doctor) and slot.required_doctors_count < 2:
            return False
        return True

    def is_partial_valid(self, assignments: list, slot_index: int, scenario: HospitalScenario) -> bool:
        """Zkontroluje přítomnost či nepřítomnost souvisejících lékařů na právě obsazené směně."""
        if scenario.get_slot(slot_index).weekday not in self._active_weekdays:
            return True
        assigned = assignments[slot_index]
        if scenario.get_doctor_index(self._primary_doctor) not in assigned:
            return True
        partner_present = any(scenario.get_doctor_index(name) in assigned for name in self._related_doctors)
        if self._mode == PAIR_FORBIDDEN_TOGETHER:
            return not partner_present
        return partner_present

    def to_dictionary(self) -> dict:
        """Vrátí slovníkovou reprezentaci párového pravidla pro JSON."""
        return {
            "type": RULE_DOCTOR_PAIR,
            "mode": self._mode,
            "primary_doctor": self._primary_doctor,
            "related_doctors": list(self._related_doctors),
            "active_weekdays": sorted(list(self._active_weekdays)),
        }

    def describe(self) -> str:
        """Vrátí český popis vztahu mezi lékaři."""
        partners = ", ".join(self._related_doctors)
        relation = (
            f"nesmí sloužit společně s: {partners}"
            if self._mode == PAIR_FORBIDDEN_TOGETHER
            else f"smí sloužit pouze společně s jedním z: {partners}"
        )
        if len(self._active_weekdays) == 7:
            return f"{self._primary_doctor} {relation}."
        days_text = ", ".join([WEEKDAY_NAMES[day] for day in sorted(list(self._active_weekdays))])
        return f"{self._primary_doctor} {relation} (platí pro: {days_text})."
