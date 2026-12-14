"""Modul definující třídu Schedule pro uchování a přehledné zobrazení nalezeného rozpisu."""

from src.model.doctor import SHIFT_DAY, SHIFT_NIGHT
from src.model.hospital_scenario import HospitalScenario


class Schedule:
    """Neměnná reprezentace jednoho kompletního a platného rozpisu lékařských směn."""

    def __init__(self, assignments: list):
        """
        Vytvoří neměnný rozpis směn z posloupnosti obsazení jednotlivých směn.

        :param assignments: Seznam n-tic nebo seznamů indexů lékařů pro každou směnu.
        """
        if type(assignments) not in (list, tuple) or len(assignments) == 0:
            raise ValueError("Rozpis musí obsahovat neprázdnou posloupnost přiřazených směn.")
        normalized_slots = []
        for slot_doctors in assignments:
            normalized_slots.append(tuple(sorted(slot_doctors)))
        self._assignments = tuple(normalized_slots)

    @property
    def assignments(self) -> tuple:
        """
        Vrátí neměnnou n-tici obsazení všech směn indexy lékařů.

        :return: N-tice seřazených n-tic indexů lékařů.
        """
        return self._assignments

    def __len__(self) -> int:
        """
        Vrátí celkový počet směn v rozpisu.

        :return: Počet směn.
        """
        return len(self._assignments)

    def __getitem__(self, slot_index: int) -> tuple:
        """
        Vrátí n-tici indexů lékařů přiřazených na danou směnu.

        :param slot_index: Pořadový index směny.
        :return: N-tice indexů lékařů.
        """
        return self._assignments[slot_index]

    def __eq__(self, other) -> bool:
        """
        Porovná dva rozpisy na úplnou shodu přiřazení všech směn.

        :param other: Druhý objekt k porovnání.
        :return: True, pokud oba rozpisy přiřazují stejné lékaře na všechny směny.
        """
        if not isinstance(other, Schedule):
            return False
        return self._assignments == other._assignments

    def __hash__(self) -> int:
        """
        Vrátí hash rozpisu umožňující ukládání rozpisů do množiny bez duplicit.

        :return: Celočíselný hash rozpisu.
        """
        return hash(self._assignments)

    def calculate_doctor_statistics(self, scenario: HospitalScenario) -> list:
        """
        Spočítá souhrnný počet denních, nočních a celkových směn pro každého lékaře.

        :param scenario: Scénář nemocnice, ke kterému se rozpis vztahuje.
        :return: Seznam slovníků se statistikou jednotlivých lékařů.
        """
        doctors = scenario.doctors
        slots = scenario.shift_slots
        day_counts = [0] * len(doctors)
        night_counts = [0] * len(doctors)

        for slot_index in range(len(self._assignments)):
            slot = slots[slot_index]
            for doctor_index in self._assignments[slot_index]:
                if slot.shift_type == SHIFT_DAY:
                    day_counts[doctor_index] += 1
                elif slot.shift_type == SHIFT_NIGHT:
                    night_counts[doctor_index] += 1

        statistics = []
        for doctor_index in range(len(doctors)):
            doctor = doctors[doctor_index]
            total_shifts = day_counts[doctor_index] + night_counts[doctor_index]
            statistics.append({
                "doctor": str(doctor),
                "name": doctor.name,
                "day_shifts": day_counts[doctor_index],
                "night_shifts": night_counts[doctor_index],
                "total_shifts": total_shifts,
            })
        return statistics

    def format_for_doctors(self, scenario: HospitalScenario) -> str:
        """
        Vytvoří přehlednou textovou tabulku rozpisu po dnech i souhrn úvazků lékařů.

        :param scenario: Scénář nemocnice obsahující jména lékařů a definice směn.
        :return: Víceřádkový čitelný přehled rozpisu.
        """
        lines = [f"=== Rozpis služeb: {scenario.hospital_name} ==="]
        for day_index in range(scenario.total_days):
            day_slot_index = day_index * 2
            night_slot_index = day_slot_index + 1
            day_slot = scenario.get_slot(day_slot_index)

            day_names = [str(scenario.get_doctor(index)) for index in self._assignments[day_slot_index]]
            night_names = [str(scenario.get_doctor(index)) for index in self._assignments[night_slot_index]]

            day_text = ", ".join(day_names) if len(day_names) > 0 else "(neobsazeno)"
            night_text = ", ".join(night_names) if len(night_names) > 0 else "(neobsazeno)"
            day_label = f"Den {day_index + 1:2d} ({day_slot.weekday_name():7s})"
            lines.append(
                f"{day_label} | Denní (07-19): {day_text} | Noční (19-07): {night_text}"
            )

        lines.append("--- Souhrn služeb lékařů ---")
        for item in self.calculate_doctor_statistics(scenario):
            lines.append(
                f"  {item['doctor']}: celkem {item['total_shifts']} "
                f"(denní: {item['day_shifts']}, noční: {item['night_shifts']})"
            )
        return "\n".join(lines)

    def to_dictionary(self, scenario: HospitalScenario) -> dict:
        """
        Převede rozpis do strukturovaného slovníku pro export do JSON.

        :param scenario: Scénář nemocnice.
        :return: Slovník s denním rozpisem a statistikami lékařů.
        """
        days_export = []
        for day_index in range(scenario.total_days):
            day_slot_index = day_index * 2
            night_slot_index = day_slot_index + 1
            day_slot = scenario.get_slot(day_slot_index)
            days_export.append({
                "day_number": day_index + 1,
                "weekday": day_slot.weekday_name(),
                "day_shift": [
                    scenario.get_doctor(index).name for index in self._assignments[day_slot_index]
                ],
                "night_shift": [
                    scenario.get_doctor(index).name for index in self._assignments[night_slot_index]
                ],
            })
        return {
            "hospital_name": scenario.hospital_name,
            "days": days_export,
            "statistics": self.calculate_doctor_statistics(scenario),
        }
