"""Jednoduchý model nemocnice: lékař, scénář směn a textový výpis rozpisu."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
WEEKDAY_NAMES = ("Po", "Út", "St", "Čt", "Pá", "So", "Ne")


class Doctor:
    """Reprezentuje lékaře, jeho atestace a preferovaný typ směny."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """Vytvoří lékaře a ověří jeho jméno a atestace."""
        self.name = name
        self.qualifications = set()
        if qualifications is not None:
            for item in qualifications:
                cleaned = item.strip().lower()
                if len(cleaned) > 0:
                    self.qualifications.add(cleaned)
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

    def has_qualification(self, qualification: str) -> bool:
        """Vrátí True, pokud lékař má zadanou atestaci."""
        return qualification.strip().lower() in self.qualifications

    def __str__(self) -> str:
        """Vrátí jméno lékaře včetně případných atestací."""
        if len(self.qualifications) == 0:
            return self._name
        return f"{self._name} [{', '.join(sorted(list(self.qualifications)))}]"


class HospitalScenario:
    """Uchovává lékaře, parametry směn a seznam pravidel jedné nemocnice."""

    def __init__(self, hospital_name: str, total_days: int, doctors: list, start_weekday: int = 0,
                 weekday_day_doctors: int = 1, weekend_day_doctors: int = 1,
                 weekday_night_doctors: int = 1, weekend_night_doctors: int = 1,
                 day_qualifications=None, night_qualifications=None, rules=None):
        """Inicializuje scénář nemocnice a vytvoří mapu jméno -> index lékaře."""
        if len(hospital_name.strip()) == 0 or total_days < 1 or len(doctors) == 0:
            raise ValueError("Neplatný scénář nemocnice.")
        self.hospital_name = hospital_name.strip()
        self.total_days = total_days
        self.total_slots = total_days * 2
        self.start_weekday = start_weekday
        self.weekday_day_doctors = weekday_day_doctors
        self.weekend_day_doctors = weekend_day_doctors
        self.weekday_night_doctors = weekday_night_doctors
        self.weekend_night_doctors = weekend_night_doctors
        self.day_qualifications = day_qualifications if day_qualifications is not None else {}
        self.night_qualifications = night_qualifications if night_qualifications is not None else {}
        self.doctors = doctors
        self.rules = list(rules) if rules is not None else []
        self._doctor_index = {}
        for index in range(len(doctors)):
            self._doctor_index[doctors[index].name] = index

    def get_doctor_index(self, doctor_name: str) -> int:
        """Vrátí index lékaře podle jeho jména."""
        return self._doctor_index[doctor_name]

    def slot_day(self, slot_index: int) -> int:
        """Vrátí index dne (od 0) pro zadanou směnu."""
        return slot_index // 2

    def slot_weekday(self, slot_index: int) -> int:
        """Vrátí den v týdnu (0 = Po až 6 = Ne) pro zadanou směnu."""
        return (self.start_weekday + slot_index // 2) % 7

    def slot_type(self, slot_index: int) -> str:
        """Vrátí typ směny (DAY pro sudé indexy, NIGHT pro liché)."""
        return SHIFT_DAY if slot_index % 2 == 0 else SHIFT_NIGHT

    def required_doctors(self, slot_index: int) -> int:
        """Vrátí požadovaný počet lékařů na dané směně."""
        is_weekend = self.slot_weekday(slot_index) in (5, 6)
        if self.slot_type(slot_index) == SHIFT_DAY:
            return self.weekend_day_doctors if is_weekend else self.weekday_day_doctors
        return self.weekend_night_doctors if is_weekend else self.weekday_night_doctors

    def required_qualifications(self, slot_index: int) -> dict:
        """Vrátí slovník požadovaných atestací pro danou směnu."""
        return self.day_qualifications if self.slot_type(slot_index) == SHIFT_DAY else self.night_qualifications


def format_schedule(assignments: tuple, scenario: HospitalScenario) -> str:
    """Vytvoří čitelnou tabulku rozpisu po dnech a souhrn služeb lékařů."""
    lines = [f"=== {scenario.hospital_name} ==="]
    counts = [0] * len(scenario.doctors)
    for day_index in range(scenario.total_days):
        day_slot = day_index * 2
        day_names = []
        for doctor_index in assignments[day_slot]:
            day_names.append(str(scenario.doctors[doctor_index]))
            counts[doctor_index] += 1
        night_names = []
        for doctor_index in assignments[day_slot + 1]:
            night_names.append(str(scenario.doctors[doctor_index]))
            counts[doctor_index] += 1
        weekday = WEEKDAY_NAMES[scenario.slot_weekday(day_slot)]
        lines.append(f"Den {day_index + 1:2d} ({weekday}) | Denní: {', '.join(day_names)} | Noční: {', '.join(night_names)}")
    lines.append("--- Souhrn služeb ---")
    for index in range(len(scenario.doctors)):
        lines.append(f"  {scenario.doctors[index]}: {counts[index]} směn")
    return "\n".join(lines)
