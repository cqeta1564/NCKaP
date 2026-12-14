"""Modul definující třídu Doctor pro reprezentaci lékaře a jeho vlastností."""

SHIFT_DAY = "DAY"
SHIFT_NIGHT = "NIGHT"
SHIFT_ANY = "ANY"
ALLOWED_SHIFT_PREFERENCES = (SHIFT_DAY, SHIFT_NIGHT, SHIFT_ANY)


class Doctor:
    """Reprezentuje jednoho lékaře v nemocnici včetně jeho atestací a preference směn."""

    def __init__(self, name: str, qualifications=None, preferred_shift_type: str = SHIFT_ANY):
        """
        Inicializuje novou instanci lékaře s validací vstupních údajů.

        :param name: Unikátní jméno lékaře.
        :param qualifications: Kolekce názvů atestací nebo None.
        :param preferred_shift_type: Nezávazná preference směny (DAY, NIGHT nebo ANY).
        """
        self.name = name
        self.qualifications = qualifications if qualifications is not None else set()
        self.preferred_shift_type = preferred_shift_type

    @property
    def name(self) -> str:
        """
        Vrátí jméno lékaře.

        :return: Jméno lékaře jako neprázdný řetězec.
        """
        return self._name

    @name.setter
    def name(self, value: str):
        """
        Nastaví a zvaliduje jméno lékaře.

        :param value: Nové jméno lékaře.
        """
        if type(value) is not str or len(value.strip()) == 0:
            raise ValueError("Jméno lékaře musí být neprázdný textový řetězec.")
        self._name = value.strip()

    @property
    def qualifications(self) -> set:
        """
        Vrátí kopii množiny atestací lékaře.

        :return: Množina názvů atestací v malých písmenech.
        """
        return set(self._qualifications)

    @qualifications.setter
    def qualifications(self, values):
        """
        Nastaví a zvaliduje množinu atestací lékaře.

        :param values: Iterovatelná kolekce textových názvů atestací.
        """
        if type(values) not in (set, list, tuple):
            raise ValueError("Atestace musí být zadány jako seznam, n-tice nebo množina.")
        normalized_qualifications = set()
        for item in values:
            if type(item) is not str or len(item.strip()) == 0:
                raise ValueError("Každá atestace musí být neprázdný textový řetězec.")
            normalized_qualifications.add(item.strip().lower())
        self._qualifications = normalized_qualifications

    @property
    def preferred_shift_type(self) -> str:
        """
        Vrátí nezávazně preferovaný typ směny lékaře.

        :return: Hodnota DAY, NIGHT nebo ANY.
        """
        return self._preferred_shift_type

    @preferred_shift_type.setter
    def preferred_shift_type(self, value: str):
        """
        Nastaví nezávaznou preferenci typu směny.

        :param value: Požadovaná preference (DAY, NIGHT nebo ANY).
        """
        if type(value) is not str:
            raise ValueError("Preference směny musí být textový řetězec.")
        normalized_value = value.strip().upper()
        if normalized_value not in ALLOWED_SHIFT_PREFERENCES:
            raise ValueError(f"Nepovolená preference směny: {value}.")
        self._preferred_shift_type = normalized_value

    def has_qualification(self, qualification: str) -> bool:
        """
        Ověří, zda má lékař zadanou atestaci.

        :param qualification: Název hledané atestace.
        :return: True, pokud lékař atestaci vlastní, jinak False.
        """
        if type(qualification) is not str:
            return False
        return qualification.strip().lower() in self._qualifications

    def prefers_shift(self, shift_type: str) -> bool:
        """
        Zjistí, zda zadaný typ směny odpovídá měkké preferenci lékaře.

        :param shift_type: Typ směny (DAY nebo NIGHT).
        :return: True, pokud lékař tento typ směny preferuje, jinak False.
        """
        return self._preferred_shift_type == shift_type

    def to_dictionary(self) -> dict:
        """
        Převede instanci lékaře na slovník vhodný pro uložení do JSON.

        :return: Slovník s atributy lékaře.
        """
        return {
            "name": self._name,
            "qualifications": sorted(list(self._qualifications)),
            "preferred_shift_type": self._preferred_shift_type,
        }

    @staticmethod
    def from_dictionary(data: dict):
        """
        Vytvoří instanci lékaře ze slovníku načteného z konfigurace.

        :param data: Slovník obsahující klíč name a volitelně qualifications a preferred_shift_type.
        :return: Nová instance třídy Doctor.
        """
        if type(data) is not dict or "name" not in data:
            raise ValueError("Záznam lékaře musí být slovník obsahující klíč 'name'.")
        qualifications = data.get("qualifications", [])
        preferred_shift_type = data.get("preferred_shift_type", SHIFT_ANY)
        return Doctor(data["name"], qualifications, preferred_shift_type)

    def __str__(self) -> str:
        """
        Vrátí čitelnou textovou reprezentaci lékaře včetně jeho atestací.

        :return: Formátovaný popis lékaře.
        """
        if len(self._qualifications) == 0:
            return self._name
        joined_qualifications = ", ".join(sorted(list(self._qualifications)))
        return f"{self._name} [{joined_qualifications}]"

    def __eq__(self, other) -> bool:
        """
        Porovná dva lékaře podle jejich unikátního jména.

        :param other: Druhý objekt k porovnání.
        :return: True, pokud jde o lékaře se stejným jménem, jinak False.
        """
        if not isinstance(other, Doctor):
            return False
        return self._name == other._name

    def __hash__(self) -> int:
        """
        Vrátí hash lékaře odvozený z jeho jména pro ukládání do množin a slovníků.

        :return: Celočíselný hash objektu.
        """
        return hash(self._name)
