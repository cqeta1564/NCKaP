# Plánování směn v malé nemocnici (NCKaP)

Univerzální konzolová aplikace v jazyce **Python 3** pro generování a vyhledávání přípustných rozpisů 12hodinových (denních a nočních) služeb lékařů v nemocnici s využitím **skutečného fyzicky paralelního zpracování (`multiprocessing`)**.

Školní projekt předmětu **Programové vybavení (PV)** na **SPŠE Ječná** (autor: **Matyáš Potocký**).  
Kompletní technická a architektonická dokumentace se nachází v souboru [`doc/documentation.md`](doc/documentation.md).

---

## 1. Požadavky na prostředí

- **Operační systém:** Windows 10 / 11 (plně kompatibilní také s Linux / macOS)
- **Interpret:** Python **3.8 nebo novější** dostupný v systémové proměnné `PATH` jako `python`
- **Externí knihovny:** **Žádné** – aplikace využívá výhradně standardní knihovnu jazyka Python, takže ji lze okamžitě spustit na libovolném školním PC **zcela bez IDE** a bez instalace balíčků přes `pip`.

---

## 2. Spuštění aplikace a testů bez IDE

### Spuštění aplikace
Ve Windows stačí dvakrát kliknout na soubor:
```bat
bin\run.bat
```
nebo v příkazové řádce (`cmd.exe` / PowerShell) v kořenové složce projektu spustit:
```bat
python src\main.py
```

Volitelné přepínače příkazové řádky:
- `bin\run.bat --config config\vu3_qualifications.json` – načte při startu konkrétní JSON scénář nemocnice (výpočet se stále nespustí automaticky a čeká na pokyn uživatele).
- `bin\run.bat --unlock` – vynutí uvolnění binárního zámku `lock.dat`, pokud předchozí běh skončil tvrdým restartem či pádem operačního systému.

### Spuštění automatizovaných unit testů
```bat
bin\run_tests.bat
```
nebo přímo:
```bat
python -m unittest discover -s test -v
```

---

## 3. Ovládání aplikace (Interaktivní menu)

Po spuštění aplikace **automaticky nezahajuje žádný výpočet**. Po celou dobu běhu – včetně okamžiků, kdy paralelní výpočetní procesy vytěžují všechna jádra CPU na 100 % – zůstává konzolové rozhraní plně interaktivní:

| Volba | Funkce | Popis chování |
| :---: | :--- | :--- |
| `1` | **START** | Zahájí fyzicky paralelní vyhledávání rozpisů na pozadí podle aktuální konfigurace. |
| `2` | **STATUS** | Vypíše celkový stav výpočtu, aktivní čas, počet nalezených rozpisů, prohledané uzly a detailní činnost každého výpočetního procesu (`PID`, stav, aktuální úloha, uzly, řešení). |
| `3` | **PAUSE** | Okamžitě pozastaví všechny výpočetní procesy pomocí `multiprocessing.Event` (0 % vytížení CPU během pauzy). |
| `4` | **RESUME** | Obnoví pozastavený výpočet přesně z místa přerušení. |
| `5` | **RESTART** | Čistě ukončí aktuální výpočet, vynuluje počítadla a spustí vyhledávání znovu od začátku. |
| `6` | **STOP** | Zastaví běžící výpočet a ukončí pracovní procesy bez zavření samotné aplikace (umožní ihned upravit pravidla či scénář). |
| `7` | **Výsledky a export** | Zobrazí přehledný kalendář směn po dnech i souhrn služeb jednotlivých lékařů a umožní export do `TXT`, `CSV` nebo `JSON` ve složce `output/`. |
| `8` | **Nastavení běhu** | Volba počtu procesů a jednoho ze 3 režimů: **BEZ OMEZENÍ** (`UNLIMITED`), **LIMIT N** (`LIMIT`) nebo **TIMEOUT X** (`TIMEOUT`). |
| `9` | **JSON soubory** | Rychlé načtení libovolného scénáře ze složky `config/` nebo uložení aktuálně rozpracovaného scénáře do JSON. |
| `10` | **Editor scénáře** | Interaktivní průvodce pro vytvoření nové nemocnice, přidání/úpravu/odebrání lékařů, úpravu kapacit/atestací či denních výjimek směn a přidávání či odebírání pravidel přímo v konzoli (i během probíhajícího výpočtu). |
| `11` | **LOG činnosti** | Zobrazí poslední záznamy z crash-safe logu procesů a vláken (`logs/activity_*.log`). |
| `12` | **Živé sledování** | Průběžně vypisuje postup běžícího výpočtu každých 0,5 s až do dokončení (`Ctrl+C` vrátí zpět do menu bez přerušení výpočtu). |
| `0` | **EXIT** | Bezodkladně ukončí všechny výpočetní procesy i vlákna, uvolní zámek `lock.dat` a ukončí aplikaci. |

---

## 4. Připravené ukázkové konfigurace (`config/`)

- `config/app_settings.json` – globální nastavení počtu procesů, režimu běhu a kapacity ukládání.
- `config/vo1_simple.json` – 2 lékaři, 2 dny, ověření úplnosti (4 přípustné rozpisy).
- `config/vt2_availability.json` – 5 lékařů, 7 dnů, dostupnost, min/max směn za týden, odpočinek po noční.
- `config/vu3_qualifications.json` – 8 lékařů, chirurgické atestace, odborný dohled, zakázaná dvojice, zákaz 2 nočních po sobě.
- `config/o4v_four_weeks.json` – 10 lékařů, 28 dnů (4 týdny), dovolená, výjimka pro poslední pondělí, změna směn po 2 týdnech, měkké preference.
- `config/r5x_shortage.json` – 6 lékařů, v pátek 4 nedostupní (okamžitá detekce neřešitelnosti).

---

## 5. Struktura projektu

- `/bin` – spouštěcí skripty pro Windows (`run.bat`, `run_tests.bat`) pro běh bez IDE
- `/config` – konfigurační JSON soubory aplikace a modelových nemocnic
- `/doc` – kompletní projektová dokumentace ([`doc/documentation.md`](doc/documentation.md))
- `/logs` – crash-safe záznamy o činnosti výpočetních procesů a vláken
- `/output` – exportované rozpisy směn (`TXT`, `CSV`, `JSON`)
- `/src` – zdrojové kódy rozdělené do balíčků `model`, `rules`, `engine`, `storage` a `ui`
- `/test` – automatizované unit a integrační testy (`unittest`)
