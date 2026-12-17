"""Model nemocnice, rozhraní pravidel a načítání scénářů z JSON."""

import json

WEEKDAYS = ("Po", "Út", "St", "Čt", "Pá", "So", "Ne")


class Doctor:
    """Lékař se jménem, atestacemi a preferencí typu směny."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = "ANY"):
        """Uloží jméno, atestace a preferenci směny."""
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
        """Nastaví neprázdné jméno lékaře."""
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře nesmí být prázdné.")
        self._name = value.strip()

    def __str__(self) -> str:
        """Vrátí jméno lékaře i s případnými atestacemi."""
        return self._name if len(self.qualifications) == 0 else f"{self._name} [{', '.join(sorted(list(self.qualifications)))}]"


class SchedulingRuleInterface:
    """Rozhraní pro pravidla plánování směn."""

    def is_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří, zda částečný rozpis po obsazení směny slot_index splňuje pravidlo."""
        raise NotImplementedError("Metoda musí být implementována v potomkovi.")


class HospitalRule(SchedulingRuleInterface):
    """Univerzální pravidlo podporující všech 6 typů omezení ze scénářů VO1-R5X."""

    def __init__(self, data: dict):
        """Načte typ pravidla a jeho parametry ze slovníku z JSON."""
        self.rule_type = str(data.get("type", "")).strip().upper()
        if self.rule_type not in ("MAX_ONE_SHIFT_PER_DAY", "REST_AFTER_NIGHT", "MAX_CONSECUTIVE", "DOCTOR_AVAILABILITY", "SHIFT_COUNT_LIMIT", "DOCTOR_PAIR"):
            raise ValueError(f"Neznámý typ pravidla: {self.rule_type}")
        self.data = dict(data)
        self.forbidden_days = set(data.get("forbidden_days") or [])
        self.forbidden_weekdays = set(data.get("forbidden_weekdays") or [])
        self.exception_days = set(data.get("exception_days") or [])
        self.active_weekdays = set(range(7)) if data.get("active_weekdays") is None else set(data["active_weekdays"])

    def allows_doctor(self, doctor_index: int, slot_index: int, scenario) -> bool:
        """Statická kontrola dostupnosti jednoho lékaře pro směnu slot_index."""
        if self.rule_type != "DOCTOR_AVAILABILITY" or doctor_index != scenario.doctor_index[self.data["doctor_name"]]:
            return True
        day = slot_index // 2
        if day < self.data.get("from_day", 0) or (self.data.get("to_day") is not None and day > self.data["to_day"]):
            return True
        if day in self.forbidden_days or (scenario.slot_weekday(slot_index) in self.forbidden_weekdays and day not in self.exception_days):
            return False
        allowed_type = str(self.data.get("allowed_shift_type", "ANY")).upper()
        return allowed_type == "ANY" or ("DAY" if slot_index % 2 == 0 else "NIGHT") == allowed_type

    def is_valid(self, assignments: list, slot_index: int, scenario) -> bool:
        """Ověří částečný rozpis vůči typu tohoto pravidla."""
        if self.rule_type == "DOCTOR_AVAILABILITY":
            return True
        assigned = assignments[slot_index]
        target = scenario.doctor_index[self.data["doctor_name"]] if self.data.get("doctor_name") else None

        if self.rule_type == "MAX_ONE_SHIFT_PER_DAY":
            if slot_index % 2 == 0:
                return True
            for doctor_index in assigned:
                if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                    return False
            return True

        if self.rule_type == "REST_AFTER_NIGHT":
            if slot_index % 2 == 1 or slot_index == 0:
                return True
            for doctor_index in assigned:
                if (target is None or doctor_index == target) and doctor_index in assignments[slot_index - 1]:
                    return False
            return True

        if self.rule_type == "MAX_CONSECUTIVE":
            mode = self.data.get("mode", "WORKING_DAYS")
            if (mode == "NIGHT_SHIFTS" and slot_index % 2 == 0) or (mode == "DAY_SHIFTS" and slot_index % 2 == 1):
                return True
            for doctor_index in assigned:
                if target is not None and doctor_index != target:
                    continue
                streak = 0
                day = slot_index // 2
                while day >= 0:
                    day_slot = day * 2
                    worked_day = day_slot <= slot_index and doctor_index in assignments[day_slot]
                    worked_night = day_slot + 1 <= slot_index and doctor_index in assignments[day_slot + 1]
                    worked = worked_day if mode == "DAY_SHIFTS" else (worked_night if mode == "NIGHT_SHIFTS" else (worked_day or worked_night))
                    if not worked:
                        break
                    streak += 1
                    if streak > self.data["max_consecutive"]:
                        return False
                    day -= 1
            return True

        if self.rule_type == "SHIFT_COUNT_LIMIT":
            scope = self.data.get("scope", "TOTAL")
            shift_filter = str(self.data.get("shift_type", "ANY")).upper()
            min_shifts = self.data.get("min_shifts", 0)
            max_shifts = self.data.get("max_shifts")
            week_start = ((slot_index // 2) // 7) * 7
            start_slot = 0 if scope == "TOTAL" else week_start * 2
            end_slot = scenario.total_slots - 1 if scope == "TOTAL" else min(week_start + 6, scenario.total_days - 1) * 2 + 1
            remaining = 0
            if min_shifts > 0:
                for future in range(slot_index + 1, end_slot + 1):
                    if shift_filter == "ANY" or ("DAY" if future % 2 == 0 else "NIGHT") == shift_filter:
                        remaining += 1
            checked = [target] if target is not None else list(range(len(scenario.doctors)))
            for doctor_index in checked:
                count = 0
                for past in range(start_slot, slot_index + 1):
                    if (shift_filter == "ANY" or ("DAY" if past % 2 == 0 else "NIGHT") == shift_filter) and doctor_index in assignments[past]:
                        count += 1
                if (max_shifts is not None and count > max_shifts) or count + remaining < min_shifts:
                    return False
            return True

        if scenario.slot_weekday(slot_index) not in self.active_weekdays or scenario.doctor_index[self.data["primary_doctor"]] not in assigned:
            return True
        partner_found = False
        for partner in self.data["related_doctors"]:
            if scenario.doctor_index[partner] in assigned:
                partner_found = True
        return (not partner_found) if self.data["mode"] == "FORBIDDEN_TOGETHER" else partner_found


class HospitalScenario:
    """Data nemocnice: lékaři, kapacity směn, atestace a seznam pravidel."""

    def __init__(self, data: dict):
        """Sestaví scénář nemocnice ze slovníku z JSON."""
        self.hospital_name = str(data["hospital_name"]).strip()
        self.total_days = int(data["total_days"])
        self.total_slots = self.total_days * 2
        self.start_weekday = int(data.get("start_weekday", 0))
        self.weekday_day = int(data.get("weekday_day_doctors", 1))
        self.weekend_day = int(data.get("weekend_day_doctors", 1))
        self.weekday_night = int(data.get("weekday_night_doctors", 1))
        self.weekend_night = int(data.get("weekend_night_doctors", 1))
        self.day_qualifications = data.get("day_qualifications") or {}
        self.night_qualifications = data.get("night_qualifications") or {}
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
        return (self.start_weekday + slot_index // 2) % 7

    def required_doctors(self, slot_index: int) -> int:
        """Vrátí požadovaný počet lékařů na zadané směně."""
        weekend = self.slot_weekday(slot_index) in (5, 6)
        return (self.weekend_day if weekend else self.weekday_day) if slot_index % 2 == 0 else (self.weekend_night if weekend else self.weekday_night)

    def format_schedule(self, assignments: tuple) -> str:
        """Vytvoří čitelnou tabulku rozpisu po dnech a souhrn služeb."""
        lines = [f"=== {self.hospital_name} ==="]
        counts = [0] * len(self.doctors)
        for day in range(self.total_days):
            day_slot = day * 2
            day_names = []
            for index in assignments[day_slot]:
                day_names.append(str(self.doctors[index]))
                counts[index] += 1
            night_names = []
            for index in assignments[day_slot + 1]:
                night_names.append(str(self.doctors[index]))
                counts[index] += 1
            lines.append(f"Den {day + 1:2d} ({WEEKDAYS[self.slot_weekday(day_slot)]}) | D: {', '.join(day_names)} | N: {', '.join(night_names)}")
        for index in range(len(self.doctors)):
            lines.append(f"  {self.doctors[index]}: {counts[index]} směn")
        return "\n".join(lines)


def load_scenario(file_path: str) -> HospitalScenario:
    """Načte scénář nemocnice z JSON souboru."""
    with open(file_path, "r", encoding="utf-8") as config_file:
        return HospitalScenario(json.load(config_file))
