"""Model nemocnice, rozhraní pravidel a načítání scénářů z JSON."""

import json

WEEKDAYS = ("Po", "Út", "St", "Čt", "Pá", "So", "Ne")
RULE_TYPES = ("MAX_ONE_SHIFT_PER_DAY", "REST_AFTER_NIGHT", "MAX_CONSECUTIVE", "DOCTOR_AVAILABILITY", "SHIFT_COUNT_LIMIT", "DOCTOR_PAIR")


class Doctor:
    """Lékař se jménem, atestacemi a preferencí typu směny."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = "ANY"):
        """Uloží jméno, atestace a preferenci směny."""
        self.name = name
        self.qualifications = set()
        for item in qualifications or []:
            if item.strip():
                self.qualifications.add(item.strip().lower())
        self.preferred_shift_type = str(preferred_shift_type).strip().upper()

    @property
    def name(self) -> str:
        """Vrátí jméno lékaře."""
        return self._name

    @name.setter
    def name(self, value: str):
        """Nastaví neprázdné jméno lékaře."""
        if type(value) is not str or not value.strip():
            raise ValueError("Jméno lékaře nesmí být prázdné.")
        self._name = value.strip()

    def __str__(self) -> str:
        """Vrátí jméno lékaře i s případnými atestacemi."""
        return self._name if not self.qualifications else f"{self._name} [{', '.join(sorted(self.qualifications))}]"


class SchedulingRuleInterface:
    """Rozhraní, které implementuje každé pravidlo plánování směn."""

    def is_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří, zda částečný rozpis po obsazení směny slot_index splňuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class HospitalRule(SchedulingRuleInterface):
    """Pravidlo podporující všech 6 typů omezení ze scénářů VO1 až R5X."""

    def __init__(self, data: dict):
        """Načte typ pravidla a jeho parametry ze slovníku z JSON."""
        self.rule_type = str(data.get("type", "")).strip().upper()
        if self.rule_type not in RULE_TYPES:
            raise ValueError(f"Neznámý typ pravidla: {self.rule_type}")
        self.data = data

    def allows_doctor(self, doctor_index: int, slot_index: int, scenario) -> bool:
        """Statická kontrola dostupnosti jednoho lékaře pro směnu slot_index."""
        if self.rule_type != "DOCTOR_AVAILABILITY" or doctor_index != scenario.doctor_index[self.data["doctor_name"]]:
            return True
        day = slot_index // 2
        if day < self.data.get("from_day", 0) or (self.data.get("to_day") is not None and day > self.data["to_day"]):
            return True
        if day in (self.data.get("forbidden_days") or []) or (scenario.slot_weekday(slot_index) in (self.data.get("forbidden_weekdays") or []) and day not in (self.data.get("exception_days") or [])):
            return False
        allowed_type = str(self.data.get("allowed_shift_type", "ANY")).upper()
        return allowed_type == "ANY" or ("DAY" if slot_index % 2 == 0 else "NIGHT") == allowed_type

    def is_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří částečný rozpis vůči tomuto pravidlu."""
        if self.rule_type == "DOCTOR_AVAILABILITY":
            return True
        assigned = assignments[slot_index]
        target = scenario.doctor_index[self.data["doctor_name"]] if self.data.get("doctor_name") else None

        if self.rule_type in ("MAX_ONE_SHIFT_PER_DAY", "REST_AFTER_NIGHT"):
            if (self.rule_type == "MAX_ONE_SHIFT_PER_DAY" and slot_index % 2 == 0) or (self.rule_type == "REST_AFTER_NIGHT" and (slot_index % 2 == 1 or slot_index == 0)):
                return True
            for doctor_index in assigned:
                if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                    return False
            return True

        if self.rule_type == "MAX_CONSECUTIVE":
            mode = self.data.get("mode", "WORKING_DAYS")
            for doctor_index in assigned:
                if target is None or doctor_index == target:
                    streak = 0
                    day = slot_index // 2
                    while day >= 0:
                        worked_day = doctor_index in assignments[day * 2]
                        worked_night = day * 2 + 1 <= slot_index and doctor_index in assignments[day * 2 + 1]
                        if not (worked_day if mode == "DAY_SHIFTS" else (worked_night if mode == "NIGHT_SHIFTS" else (worked_day or worked_night))):
                            break
                        streak += 1
                        if streak > self.data["max_consecutive"]:
                            return False
                        day -= 1
            return True

        if self.rule_type == "SHIFT_COUNT_LIMIT":
            shift_filter = str(self.data.get("shift_type", "ANY")).upper()
            week_start = ((slot_index // 2) // 7) * 7
            is_total = self.data.get("scope", "TOTAL") == "TOTAL"
            start_slot = 0 if is_total else week_start * 2
            end_slot = scenario.total_slots - 1 if is_total else min(week_start + 6, scenario.total_days - 1) * 2 + 1
            first_slot = start_slot + (1 if shift_filter == "NIGHT" else 0)
            step = 1 if shift_filter == "ANY" else 2
            for doctor_index in ([target] if target is not None else range(len(scenario.doctors))):
                count = 0
                remaining = 0
                for check_slot in range(first_slot, end_slot + 1, step):
                    if check_slot <= slot_index:
                        if doctor_index in assignments[check_slot]:
                            count += 1
                    else:
                        remaining += 1
                if (self.data.get("max_shifts") is not None and count > self.data["max_shifts"]) or count + remaining < self.data.get("min_shifts", 0):
                    return False
            return True

        active_weekdays = self.data.get("active_weekdays")
        if (active_weekdays is not None and scenario.slot_weekday(slot_index) not in active_weekdays) or scenario.doctor_index[self.data["primary_doctor"]] not in assigned:
            return True
        for partner in self.data["related_doctors"]:
            if scenario.doctor_index[partner] in assigned:
                return self.data["mode"] != "FORBIDDEN_TOGETHER"
        return self.data["mode"] == "FORBIDDEN_TOGETHER"


class HospitalScenario:
    """Data nemocnice načtená z JSON: lékaři, kapacity, atestace a pravidla."""

    def __init__(self, data: dict):
        """Sestaví scénář nemocnice ze slovníku z JSON."""
        self.data = data
        self.hospital_name = str(data["hospital_name"]).strip()
        self.total_days = int(data["total_days"])
        self.total_slots = self.total_days * 2
        self.doctors = []
        self.doctor_index = {}
        for entry in data["doctors"]:
            doctor = Doctor(entry["name"], entry.get("qualifications"), entry.get("preferred_shift_type", "ANY"))
            self.doctor_index[doctor.name] = len(self.doctors)
            self.doctors.append(doctor)
        self.rules = []
        for entry in data.get("rules", []):
            self.rules.append(HospitalRule(entry))

    def slot_weekday(self, slot_index: int) -> int:
        """Vrátí den v týdnu (0 = Po až 6 = Ne) pro zadanou směnu."""
        return (int(self.data.get("start_weekday", 0)) + slot_index // 2) % 7

    def required_doctors(self, slot_index: int) -> int:
        """Vrátí požadovaný počet lékařů na zadané směně."""
        prefix = "weekend" if self.slot_weekday(slot_index) in (5, 6) else "weekday"
        kind = "day" if slot_index % 2 == 0 else "night"
        return int(self.data.get(f"{prefix}_{kind}_doctors", 1))

    def required_qualifications(self, slot_index: int) -> dict:
        """Vrátí slovník požadovaných atestací pro zadanou směnu."""
        return self.data.get("day_qualifications" if slot_index % 2 == 0 else "night_qualifications") or {}

    def format_schedule(self, assignments: tuple) -> str:
        """Vytvoří čitelnou tabulku rozpisu po dnech a souhrn služeb."""
        lines = [f"=== {self.hospital_name} ==="]
        counts = [0] * len(self.doctors)
        for day in range(self.total_days):
            labels = [[], []]
            for offset in (0, 1):
                for index in assignments[day * 2 + offset]:
                    labels[offset].append(str(self.doctors[index]))
                    counts[index] += 1
            lines.append(f"Den {day + 1:2d} ({WEEKDAYS[self.slot_weekday(day * 2)]}) | D: {', '.join(labels[0])} | N: {', '.join(labels[1])}")
        for index in range(len(self.doctors)):
            lines.append(f"  {self.doctors[index]}: {counts[index]} směn")
        return "\n".join(lines)


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte scénář nemocnice ze souboru JSON."""
    with open(file_path, "r", encoding="utf-8") as config_file:
        return HospitalScenario(json.load(config_file))
