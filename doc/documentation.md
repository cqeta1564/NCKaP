# Projektová dokumentace: Plánování směn v malé nemocnici (NCKaP)

---

## 1. Identifikace projektu

- **Název projektu:** Plánování směn v malé nemocnici (NCKaP)
- **Autor:** Matyáš Potocký
- **Kontaktní údaje:** `cqeta1564@gmail.com` (GitHub: `https://github.com/cqeta1564/NCKaP`)
- **Název školy:** Střední průmyslová škola elektrotechnická, Praha 2, Ječná 30
- **Předmět a charakter díla:** Školní projekt vypracovaný v rámci předmětu **Programové vybavení (PV)** ve 4. ročníku (školní rok 2026/2027)
- **Datum vypracování:** 14. prosince 2026
- **Verze dokumentace a aplikace:** `1.0.0`

---

## 2. Specifikace požadavků

### 2.1 Cíl a účel aplikace (Business Requirements)
Cílem aplikace je poskytnout univerzální, konfigurovatelný nástroj pro generování a vyhledávání přípustných rozpisů 12hodinových lékařských služeb (denní směna `07:00–19:00` a noční směna `19:00–07:00`) pro libovolné nemocniční oddělení. Protože počet kombinací u vícedenních rozpisů a většího počtu lékařů roste exponenciálně (až do miliard stavů), aplikace musí využívat **skutečný fyzický paralelismus** na více jádrech procesoru a zároveň zůstat po celou dobu běhu interaktivně ovladatelná.

### 2.2 Funkční požadavky (Functional Requirements)
1. **Univerzální model nemocnice:** Podpora libovolného počtu lékařů, odborných atestací (kvalifikací), nezávazných preferencí typu směny, libovolné délky plánovaného období a odlišných personálních i kvalifikačních požadavků pro všední dny, víkendy či konkrétní dny.
2. **Skládatelný systém pravidel:** Možnost kombinovat pravidla bez zásahu do zdrojového kódu:
   - maximálně jedna směna denně,
   - povinný odpočinek po noční směně (zákaz nástupu na denní směnu následující den),
   - omezení maximálního počtu po sobě jdoucích nočních směn, denních směn nebo pracovních dnů,
   - individuální dostupnost (dovolené, konference, zakázané dny v týdnu včetně výjimek, omezení na denní/noční směny ve vybraném časovém okně),
   - minimální a maximální počet směn za týden nebo za celé období,
   - vzájemné vztahy lékařů na směně (zákaz společné služby, podmíněná služba jen o víkendu, povinný dohled atestovaného školitele).
3. **Tři režimy vyhledávání:**
   - `UNLIMITED` (**BEZ OMEZENÍ**) – vyhledání a spočítání všech přípustných rozpisů,
   - `LIMIT` (**LIMIT N**) – vyhledání nejvýše `N` různých přípustných rozpisů a okamžité zastavení,
   - `TIMEOUT` (**TIMEOUT X**) – vyhledávání po dobu maximálně `X` aktivních sekund.
4. **Interaktivní řízení za běhu:** Po startu aplikace sama nespouští žádný výpočet. Během výpočtu umožňuje operace `START`, `STATUS` (včetně detailu každého pracovního procesu), `PAUSE`, `RESUME`, `RESTART`, `STOP` a bezodkladné ukončení `EXIT`.
5. **Prezentace a export výsledků:** Srozumitelný kalendářní výpis pro lékaře včetně souhrnné statistiky odsloužených směn a export do formátů `TXT`, `CSV` a `JSON`.
6. **Diagnostika a ochrana běhu:** Průběžné crash-safe logování činnosti všech vláken a procesů na disk s vynuceným zápisem `flush()` a binární souborový zámek `lock.dat` proti nechtěnému dvojímu spuštění aplikace.

### 2.3 Přehled případů užití (Use Case diagram)

```mermaid
flowchart LR
    USER["Uživatel (Plánovač / Vyučující)"]
    UC1["Načíst nebo upravit scénář nemocnice a pravidla (JSON / Editor)"]
    UC2["Nastavit počet procesů a režim (UNLIMITED / LIMIT / TIMEOUT)"]
    UC3["Spustit paralelní generování rozpisů (START)"]
    UC4["Zobrazit živý stav výpočtu a jednotlivých procesů (STATUS)"]
    UC5["Pozastavit a obnovit výpočet (PAUSE / RESUME)"]
    UC6["Restartovat nebo zastavit výpočet (RESTART / STOP / EXIT)"]
    UC7["Prohlédnout rozpisy a exportovat je (TXT / CSV / JSON)"]
    UC8["Analyzovat crash-safe log procesů a vláken"]

    USER --> UC1
    USER --> UC2
    USER --> UC3
    USER --> UC4
    USER --> UC5
    USER --> UC6
    USER --> UC7
    USER --> UC8
```

---

## 3. Architektura aplikace a návrhové vzory

Aplikace je rozčleněna do 5 oddělených vrstev (balíčků) podle principu jediné odpovědnosti (**SRP**):
- `src/model` – doménové entity (`Doctor`, `ShiftSlot`, `HospitalScenario`, `Schedule`),
- `src/rules` – rozhraní pravidel `SchedulingRuleInterface`, 6 konkrétních tříd pravidel a továrna `RuleFactory`,
- `src/engine` – kombinatorický generátor `combinations`, sekvenční backtracking řešič `SequentialSolver`, paralelní proces `WorkerProcess` a koordinátor `ParallelCoordinator`,
- `src/storage` – `ConfigLoader`, `ScheduleExporter`, `ActivityLogger` a binární zámek `InstanceLock`,
- `src/ui` – validovaná čtečka vstupů `InputReader` a interaktivní řadič `ConsoleController`.

### 3.1 Použité návrhové vzory
1. **Polymorfní rozhraní / Strategy (`SchedulingRuleInterface`):** Každé pravidlo zapouzdřuje vlastní validační a ořezávací algoritmus za jednotným rozhraním. Řešič iteruje nad kolekcí pravidel, aniž by znal jejich konkrétní třídy.
2. **Factory Method (`RuleFactory.create_rule`, `Doctor.from_dictionary`):** Statické tovární metody vytvářejí instance doménových objektů a pravidel z deklarativních JSON slovníků.
3. **Producer–Consumer se Sentinelem (`None`):** Koordinátor naplní `multiprocessing.Queue` disjunktními prefixovými úlohami a na konec vloží ukončovací tokeny `None` (jeden pro každý proces). Výpočetní procesy úlohy asynchronně odebírají a výsledky vkládají do výstupní fronty `result_queue`, kterou průběžně vyprazdňuje sběrné vlákno.
4. **Worker Pool (`ParallelCoordinator` + `WorkerProcess`):** Dynamicky vytváří konfigurovatelný počet OS procesů dědících z `multiprocessing.Process`.
5. **Dependency Injection:** Závislosti (koordinátor, scénář, logger, čtečka vstupů) jsou předávány konstruktorem, což eliminuje globální stav a umožňuje deterministické unit testování bez mockovacích knihoven.

### 3.2 UML diagram tříd (Class Diagram)

```mermaid
classDiagram
    class Doctor {
        -_name: str
        -_qualifications: set
        -_preferred_shift_type: str
        +has_qualification(qualification: str) bool
        +prefers_shift(shift_type: str) bool
        +to_dictionary() dict
        +from_dictionary(data: dict)$ Doctor
    }

    class ShiftSlot {
        -_slot_index: int
        -_day_index: int
        -_weekday: int
        -_shift_type: str
        -_required_doctors_count: int
        -_required_qualifications: dict
        +are_qualifications_satisfied(assigned_doctors: list) bool
    }

    class HospitalScenario {
        -_hospital_name: str
        -_total_days: int
        -_doctors: list
        -_shift_slots: list
        -_rules: list
        +get_doctor_index(doctor_name: str) int
        +get_slot(slot_index: int) ShiftSlot
    }

    class Schedule {
        -_assignments: tuple
        +calculate_doctor_statistics(scenario: HospitalScenario) list
        +format_for_doctors(scenario: HospitalScenario) str
        +to_dictionary(scenario: HospitalScenario) dict
    }

    class SchedulingRuleInterface {
        +is_doctor_allowed_on_slot(doctor_index: int, slot: ShiftSlot, scenario: HospitalScenario) bool
        +is_partial_valid(assignments: list, slot_index: int, scenario: HospitalScenario) bool
        +is_complete_valid(assignments: list, scenario: HospitalScenario) bool
        +to_dictionary() dict
        +describe() str
    }

    class RuleFactory {
        +create_rule(rule_data: dict)$ SchedulingRuleInterface
        +create_rules_list(rules_data: list)$ list
    }

    class SequentialSolver {
        -_scenario: HospitalScenario
        +check_feasibility() tuple
        +generate_prefixes(target_prefix_count: int, max_depth) tuple
        +search_from_prefix(prefix_assignments: list, start_slot_index: int, on_solution) int
        +solve(limit_count, max_stored_schedules: int) tuple
    }

    class WorkerProcess {
        -_worker_index: int
        -_task_queue: Queue
        -_result_queue: Queue
        -_run_event: Event
        -_stop_event: Event
        +run()
    }

    class ParallelCoordinator {
        -_status: str
        -_workers: list
        +configure(scenario: HospitalScenario, worker_count: int, mode: str)
        +start() bool
        +pause() bool
        +resume() bool
        +restart() bool
        +stop() bool
        +get_status() dict
    }

    class ConsoleController {
        +run_interactive_loop()
    }

    HospitalScenario *-- Doctor
    HospitalScenario *-- ShiftSlot
    HospitalScenario *-- SchedulingRuleInterface
    RuleFactory ..> SchedulingRuleInterface : creates
    SequentialSolver --> HospitalScenario
    SequentialSolver ..> Schedule : builds
    WorkerProcess --> SequentialSolver
    ParallelCoordinator *-- WorkerProcess
    ConsoleController --> ParallelCoordinator
```

---

## 4. Popis běhu aplikace (Behaviorální UML diagramy)

### 4.1 Stavový diagram výpočetního koordinátoru (UML State Diagram)

```mermaid
stateDiagram-v2
    [*] --> IDLE : Spuštění aplikace (čeká na pokyn)
    IDLE --> INFEASIBLE : START (selhala kontrola kapacity/atestací)
    IDLE --> RUNNING : START (vytvořeny prefixy a spuštěny WorkerProcess)
    RUNNING --> PAUSED : PAUSE (run_event.clear -> workeři spí na wait)
    PAUSED --> RUNNING : RESUME (run_event.set -> workeři pokračují)
    RUNNING --> COMPLETED : Vyčerpány všechny úlohy nebo dosažen LIMIT N
    RUNNING --> TIMEOUT : Vypršel aktivní čas TIMEOUT X
    RUNNING --> STOPPED : STOP / EXIT (stop_event.set)
    PAUSED --> STOPPED : STOP / EXIT (stop_event.set + run_event.set)
    COMPLETED --> RUNNING : RESTART / nový START
    TIMEOUT --> RUNNING : RESTART / nový START
    STOPPED --> RUNNING : RESTART / nový START
    INFEASIBLE --> RUNNING : Úprava scénáře a nový START
    STOPPED --> [*] : EXIT (uvolnění lock.dat)
    IDLE --> [*] : EXIT (uvolnění lock.dat)
```

### 4.2 Sekvenční diagram paralelního výpočtu, pauzy a ukončení (UML Sequence Diagram)

```mermaid
sequenceDiagram
    actor User as Uživatel
    participant UI as ConsoleController
    participant Coord as ParallelCoordinator
    participant Sup as SupervisorThread
    participant W as WorkerProcess (1..P)

    User->>UI: Volba 1 (START)
    UI->>Coord: configure(...) + start()
    Coord->>Coord: check_feasibility() + generate_prefixes()
    Coord->>W: Naplnění task_queue prefixy + P tokenů None, worker.start()
    Coord->>Sup: Spuštění dohledového a sběrného vlákna
    Coord-->>UI: Návrat řízení (konzole zůstává interaktivní)

    loop Paralelní prohledávání podstromů
        W->>W: task_queue.get() -> search_from_prefix()
        W->>Coord: Atomická inkrementace Value(found_count) + result_queue.put()
        Sup->>Coord: Průběžné odebírání z result_queue do paměti
    end

    User->>UI: Volba 3 (PAUSE)
    UI->>Coord: pause() -> run_event.clear()
    W->>W: run_event.wait() (0 % CPU, stav POZASTAVEN)

    User->>UI: Volba 2 (STATUS)
    UI->>Coord: get_status() (O(1) čtení ze sdílených Array a Value)
    Coord-->>User: Výpis stavu všech WorkerProcess

    User->>UI: Volba 4 (RESUME)
    UI->>Coord: resume() -> run_event.set()
    W->>W: Probuzení z wait() a pokračování v podstromu

    Sup->>W: Po vyčerpání fronty nebo LIMIT/TIMEOUT -> join() a uzavření front
```

---

## 5. Rozhraní, meziprocesová komunikace (IPC) a závislosti

### 5.1 Meziprocesová komunikace a synchronizační primitiva
Protože v CPythonu mechanismus **GIL** (Global Interpreter Lock) nedovoluje vláknům (`threading`) vykonávat Python bytecode paralelně na více jádrech, je výpočetní jádro postaveno na modulu `multiprocessing`:

| Primitivum | Typ | Účel a synchronizační záruka |
| :--- | :--- | :--- |
| `task_queue` | `multiprocessing.Queue` | Fronta disjunktních počátečních prefixů `(task_id, prefix)` zakončená `P` sentinely `None`. Zajišťuje dynamické vyvažování zátěže bez duplicitní práce. |
| `result_queue` | `multiprocessing.Queue` | Přenos nalezených rozpisů z pracovních procesů do `SupervisorThread`. Průběžné vyprazdňování zabraňuje zaplnění OS roury a deadlocku při `join()`. |
| `run_event` | `multiprocessing.Event` | Řízení `PAUSE` (`clear()`) a `RESUME` (`set()`). Čekající procesy volají blokující `wait()`, takže během pauzy nespotřebovávají procesorový čas. |
| `stop_event` | `multiprocessing.Event` | Okamžité čisté zastavení všech procesů při příkazu `STOP`, `EXIT`, dosažení `LIMIT N` nebo `TIMEOUT X`. |
| `found_count`, `stored_count`, `completed_tasks_count` | `multiprocessing.Value("i")` | Sdílená celočíselná počítadla v C-paměti. Složené operace (`+= 1` a kontrola `LIMIT N`) jsou vždy uzavřeny v kritické sekci `with found_count.get_lock():`. |
| `worker_states`, `worker_pids`, `worker_current_task`, `worker_visited_nodes`, `worker_found_schedules` | `multiprocessing.Array` | Sdílená pole pro okamžitou telemetrii stavu (`STATUS`). Každý proces zapisuje výhradně na svůj vlastní index `worker_index`, čímž odpadá soupeření o zámek. |
| `write_lock` | `multiprocessing.Lock` | Chrání souběžný zápis řádků do crash-safe logovacího souboru napříč procesy i vlákny. |

### 5.2 Závislosti a použité knihovny
- **Knihovny třetích stran:** **Žádné (0 externích závislostí).**
- **Standardní knihovna Pythonu 3:** `os`, `sys`, `time`, `datetime`, `json`, `csv`, `shutil`, `multiprocessing`, `threading`, `queue`, `unittest`.

---

## 6. Právní a licenční aspekty

- Projekt je originálním autorským školním dílem vytvořeným pro výukové účely na **SPŠE Ječná**.
- Zdrojový kód je poskytován pod licencí **MIT** (volné studijní i nekomerční užití se zachováním uvedení autora).
- **Právní vyloučení odpovědnosti (Disclaimer):** Modelová pravidla plánování lékařských směn slouží k demonstraci paralelních algoritmů a softwarové architektury; nenahrazují závazné pracovněprávní předpisy (zákoník práce) ani hygienické normy zdravotnických zařízení.

---

## 7. Konfigurace aplikace

### 7.1 Běhová konfigurace (`config/app_settings.json`)

| Klíč | Typ | Přípustné hodnoty | Význam |
| :--- | :--- | :--- | :--- |
| `worker_count` | `int` | `1 .. 64` (výchozí `4`) | Počet paralelních výpočetních procesů (`WorkerProcess`). |
| `mode` | `str` | `"UNLIMITED"`, `"LIMIT"`, `"TIMEOUT"` | Režim zastavení vyhledávání rozpisů. |
| `limit_count` | `int` | `>= 1` (výchozí `10`) | Hledaný počet přípustných rozpisů `N` v režimu `"LIMIT"`. |
| `timeout_seconds` | `float` | `> 0.0` (výchozí `15.0`) | Maximální aktivní doba výpočtu `X` v sekundách v režimu `"TIMEOUT"`. |
| `max_stored_schedules` | `int` | `>= 1` (výchozí `100`) | Maximální počet kompletních rozpisů uchovávaných v RAM pro zobrazení a export (chrání paměť při milionech řešení). |
| `default_scenario` | `str` | relativní cesta k `.json` | Výchozí soubor scénáře načtený po startu programu. |

### 7.2 Konfigurace scénáře nemocnice a pravidel
Každý scénář v `config/*.json` definuje:
- `hospital_name` (`str`) – název nemocnice či oddělení,
- `total_days` (`int >= 1`) – počet plánovaných dnů,
- `start_weekday` (`int 0..6`) – den v týdnu prvního dne (`0` = Pondělí až `6` = Neděle),
- `weekday_day_doctors`, `weekend_day_doctors`, `weekday_night_doctors`, `weekend_night_doctors` (`int >= 0`) – požadované počty lékařů na směnách,
- `day_qualifications`, `night_qualifications` (`dict`) – slovník minimálních počtů atestací na směně, např. `{"chirurgie": 1}`,
- `slot_overrides` (`list`) – volitelné přepisy kapacity nebo atestací pro konkrétní `day_index` a `shift_type`,
- `doctors` (`list`) – objekty `{"name": str, "qualifications": [str, ...], "preferred_shift_type": "DAY"|"NIGHT"|"ANY"}`,
- `rules` (`list`) – seznam pravidel s klíčem `"type"` z následujících 6 typů:
  1. `"MAX_ONE_SHIFT_PER_DAY"` (`doctor_name`: `str` nebo `null`)
  2. `"REST_AFTER_NIGHT"` (`doctor_name`: `str` nebo `null`)
  3. `"MAX_CONSECUTIVE"` (`max_consecutive`: `int >= 1`, `mode`: `"NIGHT_SHIFTS"|"DAY_SHIFTS"|"WORKING_DAYS"`, `doctor_name`: `str` nebo `null`)
  4. `"DOCTOR_AVAILABILITY"` (`doctor_name`: `str`, `forbidden_days`: `[int]`, `forbidden_weekdays`: `[0..6]`, `exception_days`: `[int]`, `allowed_shift_type`: `"DAY"|"NIGHT"|"ANY"`, `from_day`: `int`, `to_day`: `int` nebo `null`)
  5. `"SHIFT_COUNT_LIMIT"` (`doctor_name`: `str` nebo `null`, `scope`: `"TOTAL"|"PER_WEEK"`, `shift_type`: `"DAY"|"NIGHT"|"ANY"`, `min_shifts`: `int`, `max_shifts`: `int` nebo `null`)
  6. `"DOCTOR_PAIR"` (`mode`: `"FORBIDDEN_TOGETHER"|"REQUIRES_PARTNER"`, `primary_doctor`: `str`, `related_doctors`: `[str, ...]`, `active_weekdays`: `[0..6]`)

---

## 8. Instalace, spuštění a návod k použití

1. Zkopírujte nebo naklonujte repozitář na školní PC:
   ```bat
   git clone https://github.com/cqeta1564/NCKaP.git
   cd NCKaP
   ```
2. Ujistěte se, že nemáte otevřené žádné vývojové prostředí (pokud jde o 1. kolo odevzdání), a spusťte aplikaci dvojklikem na **`bin\run.bat`** (případně příkazem `python src\main.py`).
3. **Zadání nové slovní úlohy:**
   - Zvolte **`[10] Interaktivní editor scénáře` -> `[2] Vytvořit zcela nový scénář`** (nebo upravte JSON soubor v Poznámkovém bloku a načtěte jej přes **`[9] Načíst scénář ze souboru JSON`**).
   - Přes **`[8] Nastavit režim výpočtu`** zvolte počet procesů a režim (`UNLIMITED`, `LIMIT` nebo `TIMEOUT`).
   - Přes **`[1] START`** spusťte výpočet, přes **`[2] STATUS`** sledujte práci procesů, přes **`[3] PAUSE`** / **`[4] RESUME`** výpočet pozastavte a obnovte, a přes **`[7]`** zobrazte či exportujte nalezené rozpisy.
4. Podrobný stručný přehled příkazů obsahuje také soubor [`README.md`](../README.md).

---

## 9. Chybové stavy a postupy jejich řešení

| Chybový stav / situace | Způsob detekce a chování aplikace | Postup řešení pro uživatele |
| :--- | :--- | :--- |
| **Souběžné spuštění druhé instance (`lock.dat` obsahuje `0xFF`)** | `InstanceLock.acquire()` přečte první bajt `0xFF`, vypíše srozumitelnou chybovou zprávu a ukončí novou instanci s návratovým kódem `1`. | Použijte již běžící okno aplikace. Pokud předchozí běh skončil tvrdým pádem OS, spusťte `bin\run.bat --unlock`. |
| **Neplatný vstup z klávesnice v menu** | `InputReader` zachytí `ValueError` či hodnotu mimo rozsah v `try / except` cyklu a vyzve k opravě bez pádu programu. | Zadejte hodnotu v požadovaném formátu a rozsahu vypsaném ve výzvě. |
| **Chybný formát JSON nebo odkaz na neexistujícího lékaře v pravidle** | `ConfigLoader` zachytí chybu parsování či `KeyError` / `ValueError`, zachová předchozí platný scénář a vypíše přesnou příčinu chyby. | Opravte překlep v názvu klíče nebo jména lékaře v JSON souboru. |
| **Protichůdná pravidla / nedostatek lékařů (např. scénář `R5X` nebo konflikt dovolené s minimem směn)** | `SequentialSolver.check_feasibility()` odhalí neřešitelný den, chybějící atestaci i spor mezi dostupností a minimálním počtem směn ještě před startem procesů a přepne stav na `INFEASIBLE`. Současně metoda `check_ethical_warnings()` upozorní na chybějící etická omezení (24h služby bez odpočinku). | Upravte dostupnost lékařů, snižte požadované minimum směn nebo doplňte ochranná pravidla odpočinku. |
| **Pád / restart OS uprostřed výpočtu** | Každý řádek v `logs/activity_*.log` je ihned po zápisu vyprázdněn na disk voláním `flush()`, takže log obsahuje poslední stav každého PID až do okamžiku výpadku. | Po startu OS odemkněte `bin\run.bat --unlock` a zvolte `[11]` pro analýzu posledního souboru v `logs/`. |

---

## 10. Ověření, testování a validace

### 10.1 Automatizované unit a integrační testy (`unittest`) a pokrytí (`coverage`)
Sada **37 automatizovaných testů** ve složce `/test` (spouštěná přes `bin\run_tests.bat`) dosahuje při měření nástrojem `coverage` (`python -m coverage run --source=src -m unittest discover -s test`) celkového pokrytí **87 %** celého balíčku `src` (přičemž doménový model, pravidla, sekvenční řešič i paralelní koordinátor mají pokrytí **88–100 %**). Testy pokrývají:
- **`test_model.py`:** Tvorba entit, normalizace atestací, validace neplatných vstupů (`assertRaises(ValueError)`), detekce víkendů, bezduplicitní hashování rozpisů v `set()` (`__eq__`, `__hash__`) a formátování výstupu.
- **`test_rules.py`:** Kontrola `NotImplementedError` na rozhraní `SchedulingRuleInterface`, pozitivní, negativní i hraniční testy všech 6 pravidel, včasné ořezávání nedosažitelných minim a serializace přes `RuleFactory`.
- **`test_solver.py`:** Bezduplicitnost generátoru kombinací (`yield`) a ověření všech 5 referenčních scénářů ze zadání (`VO1`, `VT2`, `VU3`, `O4V`, `R5X`).
- **`test_parallel.py`:** Shoda paralelního enginu (více OS procesů) se sekvenčním řešičem bez jediné duplicity, atomické zastavení na přesném počtu `LIMIT N`, automatické ukončení při `TIMEOUT X`, zmrazení výpočtu při `PAUSE`, pokračování po `RESUME`, okamžitý `STOP` a zápis crash-safe logu.
- **`test_storage.py`:** Binární zámek `lock.dat` (`0x00` vs `0xFF`) včetně obnovy `--unlock`, načtení a vyřešení všech 5 JSON souborů v `config/`, exporty `TXT`/`CSV`/`JSON` a testování smyček `InputReader` i `ConsoleController`.

### 10.2 Důkaz správnosti a úplnosti na scénáři `VO1`
Ve scénáři `VO1` pracují 2 lékaři (`Adam`, `Barbora`) po dobu 2 dnů (Pondělí, Úterý). Každý den má 1 denní a 1 noční směnu po 1 lékaři, žádný lékař nesmí mít obě směny v tentýž den:
- V Pondělí existují právě 2 přípustná obsazení dvojice `(Denní, Noční)`: `(Adam, Barbora)` nebo `(Barbora, Adam)`.
- V Úterý nezávisle existují opět právě 2 přípustná obsazení: `(Adam, Barbora)` nebo `(Barbora, Adam)`.
- Podle kombinatorického pravidla součinu existují celkem $2 \times 2 = 4$ přípustné rozpisy. Sekvenční i paralelní řešič v režimu `UNLIMITED` naleznou **přesně tyto 4 unikátní rozpisy**, čímž je doložena úplnost i absence duplicit.

---

## 11. Přehled verzí a známá omezení (Issues & Limitations)

### 11.1 Historie verzí
- `v0.1.0` – Doménový model nemocnice, lékařů, směn a rozpisů + unit testy modelu.
- `v0.2.0` – Rozhraní `SchedulingRuleInterface`, 6 skládatelných pravidel a továrna `RuleFactory`.
- `v0.3.0` – Generátor kombinací (`yield`) a sekvenční backtracking řešič s ořezáváním a kontrolou proveditelnosti.
- `v0.4.0` – Fyzicky paralelní `WorkerProcess`, `ParallelCoordinator`, synchronizační primitiva a crash-safe `ActivityLogger`.
- `v0.5.0` – Binární zámek `lock.dat`, JSON konfigurace `VO1`–`R5X`, exportéry `TXT/CSV/JSON`, konzolové UI a `.bat` skripty.
- `v1.0.0` – Kompletní dokumentace, UML diagramy, měření pokrytí a finální validace.

### 11.2 Známá omezení aplikace
1. **Exponenciální složitost režimu `UNLIMITED`:** U velkých oddělení s volnými pravidly (např. 10 lékařů na 28 dnů) existují miliardy platných rozpisů. Vyhledání *všech* řešení v režimu `UNLIMITED` je z principu kombinatorické explose časově neúnosné – pro tyto úlohy jsou určeny režimy `LIMIT N` a `TIMEOUT X`.
2. **Kapacita ukládání plných rozpisů v RAM (`max_stored_schedules`):** Aby při milionech nalezených řešení nedošlo k vyčerpání operační paměti ani zahlcení meziprocesové fronty, ukládá koordinátor do paměti prvních `max_stored_schedules` kompletních objektů `Schedule`, zatímco atomické počítadlo `found_count` přesně eviduje celkový počet všech nalezených řešení.
3. **Měkké preference (`preferred_shift_type`):** Preference lékařů určují pořadí prohledávání kandidátů ve větvení (takže první nalezené rozpisy v režimu `LIMIT` přirozeně upřednostňují přání lékařů), nepředstavují však globální váhovou optimalizaci přes všechny existující rozpisy.
4. **Kalendářní svátky:** Aplikace modeluje dny relativními indexy `1..N` a dny v týdnu `Pondělí..Neděle`; státní svátky se zadávají jako konkrétní čísla dnů v `slot_overrides` nebo `forbidden_days`.

---

## 12. Databáze, síťová komunikace a externí služby (body 12–14)

- **Databáze:** Aplikace nevyužívá relační ani jiný databázový server – veškerá data jsou držena v paměťových strukturách a konfigurována/exportována souborově.
- **Síťová komunikace:** Aplikace neotevírá žádné síťové porty ani nevyužívá síťové protokoly; komunikace mezi procesy probíhá výhradně lokálně přes IPC mechanismy operačního systému (`multiprocessing`).
- **Externí služby a hardware:** Kromě vícejádrového CPU školního počítače a standardního interpretu Pythonu 3 nevyžaduje aplikace žádný externí software ani serverové služby.

---

## 13. Specifikace formátů pro import a export dat (bod 15)

### 13.1 Vstupní formát (Import scénáře – JSON, UTF-8)
- **Povinné položky kořenového objektu:**
  - `hospital_name` (`string`, neprázdný),
  - `total_days` (`integer >= 1`),
  - `doctors` (`array` neprázdný; každý prvek musí obsahovat povinný klíč `name` typu `string`).
- **Nepovinné položky kořenového objektu (s výchozími hodnotami):**
  - `start_weekday` (`0`), `weekday_day_doctors` (`1`), `weekend_day_doctors` (`1`), `weekday_night_doctors` (`1`), `weekend_night_doctors` (`1`), `day_qualifications` (`{}`), `night_qualifications` (`{}`), `slot_overrides` (`[]`), `rules` (`[]`).

### 13.2 Výstupní formáty (Export rozpisů ve složce `output/`, UTF-8)
- **Textový report (`.txt`):** Čitelná denní tabulka rozpisu (`Den`, `Den v týdnu`, `Denní (07-19)`, `Noční (19-07)`) následovaná souhrnem celkových, denních a nočních služeb každého lékaře.
- **Tabulkový export (`.csv`):** Kódování UTF-8, oddělovač sloupců `;`, hlavička `Rozpis_cislo;Den_cislo;Den_v_tydnu;Denni_smena;Nocni_smena`.
- **Strukturovaný export (`.json`):** Kořenový objekt s klíči `hospital_name`, `exported_schedules_count` a polem `schedules` obsahujícím pole `days` a pole `statistics`.
- **Crash-safe log (`logs/activity_*.log`):** Řádkový textový formát `YYYY-MM-DD HH:MM:SS.mmm | PID=<cislo> | < proces/vlakno > | < KOD_UDALOSTI > | < detail >` zapisovaný s meziprocesovým zámkem a okamžitým `flush()`.
