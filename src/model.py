"""Model nemocnice, 6 pravidel přes SchedulingRuleInterface a načítání JSON."""

import json

WEEKDAY_NAMES = ("Po", "Út", "St", "Čt", "Pá", "So", "Ne")


class Doctor:
    """Reprezentuje lékaře, jeho atestace a preferovaný typ směny."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = "ANY"):
        """Uloží jméno, atestace a preferenci směny lékaře."""
        self.name = name
        self.qualifications = set()
        for item in qualifications or []:
            if len(item.strip()) > 0:
                self.qualifications.add(item.strip().lower())
        self.preferred_shift_type = str(preferred_shift_type).strip().upper()

    @property
    def name(self) -> str:
        """Vrátí jméno lékaře."""
        return self._name

    @name.setter
    def name(self, value: str):
        """Nastaví jméno lékaře po kontrole, že není prázdné."""
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře nesmí být prázdné.")
        self._name = value.strip()

    def __str__(self) -> str:
        """Vrátí čitelné jméno lékaře i s případnými atestacemi."""
        if len(self.qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self.qualifications)))}]"


class SchedulingRuleInterface:
    """Rozhraní, které musí implementovat každé pravidlo plánování."""

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří, zda částečný rozpis po obsazení směny slot_index splňuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class MaxOneShiftPerDayRule(SchedulingRuleInterface):
    """Zakazuje denní i noční směnu téhož lékaře v jednom dni."""

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená pro všechny)."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Na noční směně zkontroluje, zda lékař nesloužil i ranní směnu."""
        if slot_index % 2 == 0:
            return True
        target = scenario.doctor_index[self.doctor_name] if self.doctor_name else None
        for doctor_index in assignments[slot_index]:
            if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                return False
        return True


class RestAfterNightShiftRule(SchedulingRuleInterface):
    """Zakazuje nástup na denní směnu hned po noční směně."""

    def __init__(self, doctor_name=None):
        """Uloží jméno lékaře (None znamená pro všechny)."""
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Na denní směně od 2. dne zkontroluje, zda lékař nesloužil předchozí noc."""
        if slot_index % 2 == 1 or slot_index == 0:
            return True
        target = scenario.doctor_index[self.doctor_name] if self.doctor_name else None
        for doctor_index in assignments[slot_index]:
            if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                return False
        return True


class MaxConsecutiveRule(SchedulingRuleInterface):
    """Omezuje maximální počet po sobě jdoucích směn nebo pracovních dnů."""

    def __init__(self, max_consecutive: int, mode: str = "WORKING_DAYS", doctor_name=None):
        """Uloží limit řady, režim (WORKING_DAYS/DAY_SHIFTS/NIGHT_SHIFTS) a jméno lékaře."""
        self.max_consecutive = max_consecutive
        self.mode = mode
        self.doctor_name = doctor_name

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Spočítá směrem zpět délku souvislé řady a porovná s limitem."""
        if (self.mode == "NIGHT_SHIFTS" and slot_index % 2 == 0) or (self.mode == "DAY_SHIFTS" and slot_index % 2 == 1):
            return True
        target = scenario.doctor_index[self.doctor_name] if self.doctor_name else None
        for doctor_index in assignments[slot_index]:
            if target is not None and doctor_index != target:
                continue
            streak = 0
            day_cursor = slot_index // 2
            while day_cursor >= 0:
                day_slot = day_cursor * 2
                worked_day = day_slot <= slot_index and doctor_index in assignments[day_slot]
                worked_night = day_slot + 1 <= slot_index and doctor_index in assignments[day_slot + 1]
                worked = worked_day if self.mode == "DAY_SHIFTS" else (worked_night if self.mode == "NIGHT_SHIFTS" else (worked_day or worked_night))
                if not worked:
                    break
                streak += 1
                if streak > self.max_consecutive:
                    return False
                day_cursor -= 1
        return True


class DoctorAvailabilityRule(SchedulingRuleInterface):
    """Omezuje dovolenou, zakázané dny v týdnu s výjimkami a typ směny lékaře."""

    def __init__(self, doctor_name: str, forbidden_days=None, forbidden_weekdays=None,
                 exception_days=None, allowed_shift_type: str = "ANY", from_day: int = 0, to_day=None):
        """Uloží parametry dostupnosti konkrétního lékaře."""
        self.doctor_name = doctor_name
        self.forbidden_days = set(forbidden_days or [])
        self.forbidden_weekdays = set(forbidden_weekdays or [])
        self.exception_days = set(exception_days or [])
        self.allowed_shift_type = allowed_shift_type.upper()
        self.from_day = from_day
        self.to_day = to_day

    def allows(self, doctor_index: int, slot_index: int, scenario) -> bool:
        """Vrátí False, pokud lékař na tuto směnu nesmí nastoupit."""
        if doctor_index != scenario.doctor_index[self.doctor_name]:
            return True
        day_index = slot_index // 2
        if day_index < self.from_day or (self.to_day is not None and day_index > self.to_day):
            return True
        if day_index in self.forbidden_days:
            return False
        if scenario.slot_weekday(slot_index) in self.forbidden_weekdays and day_index not in self.exception_days:
            return False
        shift_type = "DAY" if slot_index % 2 == 0 else "NIGHT"
        return self.allowed_shift_type == "ANY" or shift_type == self.allowed_shift_type

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Dostupnost je již zkontrolována předem při výběru kandidátů."""
        return True


class ShiftCountLimitRule(SchedulingRuleInterface):
    """Omezuje minimální a maximální počet směn za týden nebo za celé období."""

    def __init__(self, doctor_name=None, scope: str = "TOTAL", shift_type: str = "ANY", min_shifts: int = 0, max_shifts=None):
        """Uloží rozsah, typ směn a meze min/max."""
        self.doctor_name = doctor_name
        self.scope = scope
        self.shift_type = shift_type.upper()
        self.min_shifts = min_shifts
        self.max_shifts = max_shifts

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří nepřekročení maxima a zda ještě zbývá dost směn na splnění minima."""
        if self.scope == "TOTAL":
            start_slot = 0
            end_slot = scenario.total_slots - 1
        else:
            week_start = ((slot_index // 2) // 7) * 7
            start_slot = week_start * 2
            end_slot = min(week_start + 6, scenario.total_days - 1) * 2 + 1

        checked = [scenario.doctor_index[self.doctor_name]] if self.doctor_name else list(range(len(scenario.doctors)))
        remaining = 0
        if self.min_shifts > 0:
            for future in range(slot_index + 1, end_slot + 1):
                if self.shift_type == "ANY" or ("DAY" if future % 2 == 0 else "NIGHT") == self.shift_type:
                    remaining += 1

        for doctor_index in checked:
            count = 0
            for past in range(start_slot, slot_index + 1):
                if (self.shift_type == "ANY" or ("DAY" if past % 2 == 0 else "NIGHT") == self.shift_type) and doctor_index in assignments[past]:
                    count += 1
            if (self.max_shifts is not None and count > self.max_shifts) or count + remaining < self.min_shifts:
                return False
        return True


class DoctorPairRule(SchedulingRuleInterface):
    """Zákaz společné služby lékařů nebo povinný dohled kolegou."""

    def __init__(self, mode: str, primary_doctor: str, related_doctors: list, active_weekdays=None):
        """Uloží typ vztahu, hlavního lékaře, kolegy a dny platnosti."""
        self.mode = mode
        self.primary_doctor = primary_doctor
        self.related_doctors = list(related_doctors)
        self.active_weekdays = set(range(7)) if active_weekdays is None else set(active_weekdays)

    def is_partial_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Zkontroluje přítomnost či nepřítomnost kolegů na směně."""
        if scenario.slot_weekday(slot_index) not in self.active_weekdays:
            return True
        assigned = assignments[slot_index]
        if scenario.doctor_index[self.primary_doctor] not in assigned:
            return True
        partner_found = False
        for partner_name in self.related_doctors:
            if scenario.doctor_index[partner_name] in assigned:
                partner_found = True
        return (not partner_found) if self.mode == "FORBIDDEN_TOGETHER" else partner_found


class HospitalScenario:
    """Uchovává celý popis nemocnice: lékaře, kapacity, atestace a pravidla."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, rules=None):
        """Inicializuje parametry nemocnice a index lékařů podle jména."""
        self.hospital_name = hospital_name.strip()
        self.total_days = total_days
        self.total_slots = total_days * 2
        self.start_weekday = start_weekday
        self.weekday_day_doctors = weekday_day_doctors
        self.weekend_day_doctors = weekend_day_doctors
        self.weekday_night_doctors = weekday_night_doctors
        self.weekend_night_doctors = weekend_night_doctors
        self.day_qualifications = day_qualifications or {}
        self.night_qualifications = night_qualifications or {}
        self.doctors = doctors
        self.rules = list(rules or [])
        self.doctor_index = {}
        for index in range(len(doctors)):
            self.doctor_index[doctors[index].name] = index

    def slot_weekday(self, slot_index: int) -> int:
        """Vrátí den v týdnu (0 = Po až 6 = Ne) pro danou směnu."""
        return (self.start_weekday + slot_index // 2) % 7

    def required_doctors(self, slot_index: int) -> int:
        """Vrátí požadovaný počet lékařů na dané směně."""
        weekend = self.slot_weekday(slot_index) in (5, 6)
        if slot_index % 2 == 0:
            return self.weekend_day_doctors if weekend else self.weekday_day_doctors
        return self.weekend_night_doctors if weekend else self.weekday_night_doctors


def create_rule(rule_data: dict) -> SchedulingRuleInterface:
    """Tovární funkce vytvářející pravidlo z JSON slovníku."""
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
            rule_data.get("exception_days"), rule_data.get("allowed_shift_type", "ANY"),
            rule_data.get("from_day", 0), rule_data.get("to_day"),
        )
    if rule_type == "SHIFT_COUNT_LIMIT":
        return ShiftCountLimitRule(
            rule_data.get("doctor_name"), rule_data.get("scope", "TOTAL"),
            rule_data.get("shift_type", "ANY"), rule_data.get("min_shifts", 0), rule_data.get("max_shifts"),
        )
    if rule_type == "DOCTOR_PAIR":
        return DoctorPairRule(rule_data["mode"], rule_data["primary_doctor"], rule_data["related_doctors"], rule_data.get("active_weekdays"))
    raise ValueError(f"Neznámý typ pravidla: {rule_type}")


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte scénář nemocnice, lékaře a pravidla z JSON souboru."""
    with open(file_path, "r", encoding="utf-8") as config_file:
        data = json.load(config_file)
    doctors = []
    for entry in data["doctors"]:
        doctors.append(Doctor(entry["name"], entry.get("qualifications", []), entry.get("preferred_shift_type", "ANY")))
    rules = []
    for entry in data.get("rules", []):
        rules.append(create_rule(entry))
    return HospitalScenario(
        data["hospital_name"], data["total_days"], doctors, data.get("start_weekday", 0),
        data.get("weekday_day_doctors", 1), data.get("weekend_day_doctors", 1),
        data.get("weekday_night_doctors", 1), data.get("weekend_night_doctors", 1),
        data.get("day_qualifications", {}), data.get("night_qualifications", {}), rules,
    )


def format_schedule(assignments: tuple, scenario: HospitalScenario) -> str:
    """Vytvoří přehlednou tabulku směn po dnech a počty služeb lékařů."""
    lines = [f"=== {scenario.hospital_name} ==="]
    counts = [0] * len(scenario.doctors)
    for day_index in range(scenario.total_days):
        day_slot = day_index * 2
        day_names = []
        for index in assignments[day_slot]:
            day_names.append(str(scenario.doctors[index]))
            counts[index] += 1
        night_names = []
        for index in assignments[day_slot + 1]:
            night_names.append(str(scenario.doctors[index]))
            counts[index] += 1
        weekday = WEEKDAY_NAMES[scenario.slot_weekday(day_slot)]
        lines.append(f"Den {day_index + 1:2d} ({weekday}) | Denní: {', '.join(day_names)} | Noční: {', '.join(night_names)}")
    lines.append("--- Souhrn ---")
    for index in range(len(scenario.doctors)):
        lines.append(f"  {scenario.doctors[index]}: {counts[index]} směn")
    return "\n".join(lines)
