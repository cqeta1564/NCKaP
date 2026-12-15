"""Modul pro bezpečné načítání a validaci vstupů od uživatele v cyklu pomocí try/except."""


class InputReader:
    """Zajišťuje opakované načítání a kontrolu datových typů i rozsahů z klávesnice."""

    def __init__(self, input_function=input, output_function=print):
        """
        Inicializuje čtečku vstupů s injektovanými funkcemi pro čtení a výpis (Dependency Injection).

        :param input_function: Funkce pro načtení řádku textu (výchozí vestavěný input).
        :param output_function: Funkce pro výpis hlášek uživateli (výchozí vestavěný print).
        """
        self._input_function = input_function
        self._output_function = output_function

    def _read_raw_line(self, full_prompt: str) -> str:
        """
        Načte jeden řádek vstupu a odstraní případný znak BOM i okolní bílé znaky.

        :param full_prompt: Kompletní text výzvy pro uživatele.
        :return: Očištěný textový řetězec.
        """
        return self._input_function(full_prompt).lstrip("\ufeff").strip()

    def read_non_empty_text(self, prompt: str, default_value=None) -> str:
        """
        Opakovaně vyzývá uživatele, dokud nezadá neprázdný textový řetězec.

        :param prompt: Výzva zobrazená uživateli.
        :param default_value: Volitelná výchozí hodnota použitá při stisku Enter naprázdno.
        :return: Očištěný neprázdný řetězec.
        """
        while True:
            suffix = f" [{default_value}]: " if default_value is not None else ": "
            raw_value = self._read_raw_line(prompt + suffix)
            if len(raw_value) == 0 and default_value is not None:
                return str(default_value).strip()
            if len(raw_value) > 0:
                return raw_value
            self._output_function("Chyba: Hodnota nesmí být prázdná. Zkuste to prosím znovu.")

    def read_optional_text(self, prompt: str) -> str:
        """
        Načte volitelný textový řetězec, který může zůstat prázdný.

        :param prompt: Výzva zobrazená uživateli.
        :return: Očištěný řetězec (případně prázdný).
        """
        return self._read_raw_line(prompt + ": ")

    def read_integer(
        self,
        prompt: str,
        minimum_value=None,
        maximum_value=None,
        default_value=None,
    ) -> int:
        """
        Opakovaně načítá celé číslo v zadaném rozsahu pomocí konstrukce try/except.

        :param prompt: Výzva zobrazená uživateli.
        :param minimum_value: Minimální povolená hodnota nebo None.
        :param maximum_value: Maximální povolená hodnota nebo None.
        :param default_value: Volitelná výchozí hodnota při prázdném vstupu.
        :return: Zvalidované celé číslo.
        """
        while True:
            suffix = f" [{default_value}]: " if default_value is not None else ": "
            raw_value = self._read_raw_line(prompt + suffix)
            if len(raw_value) == 0 and default_value is not None:
                return int(default_value)
            try:
                parsed_number = int(raw_value)
                if minimum_value is not None and parsed_number < minimum_value:
                    self._output_function(f"Chyba: Zadejte číslo alespoň {minimum_value}.")
                    continue
                if maximum_value is not None and parsed_number > maximum_value:
                    self._output_function(f"Chyba: Zadejte číslo nejvýše {maximum_value}.")
                    continue
                return parsed_number
            except ValueError:
                self._output_function("Chyba: Musíte zadat platné celé číslo.")

    def read_positive_float(self, prompt: str, default_value=None) -> float:
        """
        Opakovaně načítá kladné desetinné číslo pomocí konstrukce try/except.

        :param prompt: Výzva zobrazená uživateli.
        :param default_value: Volitelná výchozí hodnota při prázdném vstupu.
        :return: Kladné reálné číslo.
        """
        while True:
            suffix = f" [{default_value}]: " if default_value is not None else ": "
            raw_value = self._read_raw_line(prompt + suffix).replace(",", ".")
            if len(raw_value) == 0 and default_value is not None:
                return float(default_value)
            try:
                parsed_float = float(raw_value)
                if parsed_float <= 0.0:
                    self._output_function("Chyba: Hodnota musí být větší než 0.")
                    continue
                return parsed_float
            except ValueError:
                self._output_function("Chyba: Zadejte platné kladné číslo.")

    def read_choice(self, prompt: str, allowed_options: tuple, default_value=None) -> str:
        """
        Opakovaně načítá textovou volbu z předem definované množiny přípustných hodnot.

        :param prompt: Výzva zobrazená uživateli.
        :param allowed_options: N-tice povolených řetězců (velkými písmeny).
        :param default_value: Volitelná výchozí volba.
        :return: Vybraná hodnota převedená na velká písmena.
        """
        options_hint = "/".join(allowed_options)
        while True:
            default_hint = f" [{default_value}]" if default_value is not None else ""
            raw_value = self._read_raw_line(f"{prompt} ({options_hint}){default_hint}: ").upper()
            if len(raw_value) == 0 and default_value is not None:
                return str(default_value).upper()
            if raw_value in allowed_options:
                return raw_value
            self._output_function(f"Chyba: Povolené možnosti jsou pouze: {options_hint}.")

    def read_yes_no(self, prompt: str, default_yes: bool = True) -> bool:
        """
        Načte logické potvrzení ano/ne od uživatele.

        :param prompt: Otázka zobrazená uživateli.
        :param default_yes: Výchozí odpověď při prázdném vstupu.
        :return: True pro souhlas, False pro nesouhlas.
        """
        default_label = "A/n" if default_yes else "a/N"
        while True:
            raw_value = self._read_raw_line(f"{prompt} ({default_label}): ").lower()
            if len(raw_value) == 0:
                return default_yes
            if raw_value in ("a", "ano", "y", "yes"):
                return True
            if raw_value in ("n", "ne", "no"):
                return False
            self._output_function("Chyba: Odpovězte prosím 'a' (ano) nebo 'n' (ne).")

    def read_comma_separated_strings(self, prompt: str) -> list:
        """
        Načte seznam textových položek oddělených čárkou (prázdný vstup vrátí prázdný seznam).

        :param prompt: Výzva zobrazená uživateli.
        :return: Seznam očištěných neprázdných řetězců.
        """
        raw_line = self._read_raw_line(prompt + " (oddělené čárkou, prázdné = nic): ")
        if len(raw_line) == 0:
            return []
        items = []
        for piece in raw_line.split(","):
            cleaned = piece.strip()
            if len(cleaned) > 0:
                items.append(cleaned)
        return items

    def read_integer_list(self, prompt: str, minimum_value: int, maximum_value: int) -> list:
        """
        Opakovaně načítá čárkou oddělený seznam celých čísel v povoleném rozsahu.

        :param prompt: Výzva zobrazená uživateli.
        :param minimum_value: Nejnižší povolené číslo.
        :param maximum_value: Nejvyšší povolené číslo.
        :return: Seznam celých čísel v rozsahu minimum_value až maximum_value.
        """
        while True:
            raw_line = self._read_raw_line(
                f"{prompt} ({minimum_value}..{maximum_value}, oddělené čárkou, prázdné = nic): "
            )
            if len(raw_line) == 0:
                return []
            try:
                numbers = []
                valid = True
                for piece in raw_line.split(","):
                    cleaned = piece.strip()
                    if len(cleaned) == 0:
                        continue
                    parsed = int(cleaned)
                    if parsed < minimum_value or parsed > maximum_value:
                        self._output_function(
                            f"Chyba: Číslo {parsed} je mimo povolený rozsah {minimum_value}..{maximum_value}."
                        )
                        valid = False
                        break
                    numbers.append(parsed)
                if valid:
                    return numbers
            except ValueError:
                self._output_function("Chyba: Zadejte pouze celá čísla oddělená čárkou.")
