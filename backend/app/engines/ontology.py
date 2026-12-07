"""ESG metric ontology + deterministic unit normalisation.

The ontology is the shared vocabulary used by extraction (finding metrics),
semantic mapping (matching questions without relying on exact wording), the
calculation guardrail and the compliance engine.
"""
import re

# unit families: canonical unit and multiplicative factor to reach it
UNIT_FAMILIES = {
    "energy": ("GJ", {"gj": 1, "mj": 0.001, "tj": 1000, "kwh": 0.0036, "mwh": 3.6, "gwh": 3600, "kj": 1e-6}),
    "mass": ("tonnes", {"tonnes": 1, "tonne": 1, "t": 1, "mt": 1, "kg": 0.001, "kgs": 0.001, "kt": 1000,
                        "ktonnes": 1000, "metric tonnes": 1, "metric tons": 1, "tons": 1, "ton": 1}),
    "emissions": ("tCO2e", {"tco2e": 1, "tco2": 1, "t co2e": 1, "kgco2e": 0.001, "kg co2e": 0.001, "ktco2e": 1000,
                            "mtco2e": 1e6, "tonnes co2e": 1, "tonnes of co2e": 1, "tco₂e": 1,
                            "metric tonnes co2e": 1, "t co2": 1}),
    "water": ("kL", {"kl": 1, "m3": 1, "m³": 1, "cubic metres": 1, "cubic meters": 1, "l": 0.001, "litres": 0.001,
                     "liters": 0.001, "ml": 1000, "megalitres": 1000, "megaliters": 1000, "kilolitres": 1,
                     "kilolitre": 1}),
    "electricity": ("kWh", {"kwh": 1, "mwh": 1000, "gwh": 1e6, "wh": 0.001}),
    "volume_fuel": ("litres", {"litres": 1, "liters": 1, "l": 1, "kl": 1000, "kilolitres": 1000}),
    "gas_volume": ("m3", {"m3": 1, "m³": 1, "scm": 1, "nm3": 1}),
    "count": ("count", {"count": 1, "number": 1, "nos": 1, "no": 1, "numbers": 1, "persons": 1, "employees": 1, "people": 1, "": 1}),
    "percent": ("%", {"%": 1, "percent": 1, "per cent": 1, "pct": 1}),
    "hours": ("hours", {"hours": 1, "hrs": 1, "hr": 1, "h": 1}),
    "rate": ("rate", {"rate": 1, "per million hours": 1, "per million man-hours": 1, "": 1}),
    "currency": ("INR crore", {"inr crore": 1, "crore": 1, "cr": 1, "inr million": 0.1, "million": 0.1, "inr lakh": 0.01,
                               "lakh": 0.01, "inr": 1e-7, "usd million": 8.3}),
    "km": ("km", {"km": 1, "kms": 1, "kilometres": 1, "kilometers": 1, "miles": 1.609}),
    "passenger_km": ("pkm", {"pkm": 1, "passenger-km": 1, "passenger km": 1, "km": 1}),
}

# Units in order of regex preference (longest first)
_ALL_UNITS = sorted({u for _, (c, m) in UNIT_FAMILIES.items() for u in m if u}, key=len, reverse=True)
UNIT_RE = r"(?:" + "|".join(re.escape(u) for u in _ALL_UNITS) + r")"

# metric key -> definition
# `syn`: phrases used to find it in text AND to map free-form questions to it.
METRICS = {
    # ---------------- Environmental ----------------
    "total_energy_consumption": dict(pillar="E", family="energy", label="Total energy consumption",
        syn=["total energy consumption", "total energy consumed", "energy consumption", "energy consumed",
             "energy use", "total energy used", "energy usage"],
        desc="total energy consumed by the organisation in GJ MWh kWh across fuels and electricity"),
    "electricity_consumption": dict(pillar="E", family="electricity", label="Electricity consumption",
        syn=["grid power", "power drawn", "power used", "electricity used", "electricity usage", "electricity drawn", "power usage", "electricity demand", "grid electricity drawn", "electricity consumption", "electricity consumed", "purchased electricity", "grid electricity",
             "electricity purchased", "power consumption", "electricity use", "electrical energy consumed"],
        desc="electricity purchased from the grid and consumed in kWh MWh"),
    "renewable_electricity": dict(pillar="E", family="electricity", label="Renewable electricity",
        syn=["renewable electricity", "renewable energy consumed", "electricity from renewable",
             "renewable power", "green power", "solar electricity", "renewable energy consumption",
             "renewable energy certificates", "rec purchased", "re-certificates", "solar power", "wind power", "solar energy", "renewable energy"],
        desc="electricity or energy sourced from renewable sources such as solar wind or certificates"),
    "diesel_consumption": dict(pillar="E", family="volume_fuel", label="Diesel consumption",
        syn=["diesel usage", "diesel use", "diesel consumption", "diesel consumed", "diesel used", "diesel purchased", "high speed diesel", "hsd"],
        desc="diesel fuel consumed in generators and vehicles in litres"),
    "natural_gas_consumption": dict(pillar="E", family="gas_volume", label="Natural gas consumption",
        syn=["natural gas usage", "natural gas consumption", "natural gas consumed", "natural gas used", "png consumption", "piped natural gas",
             "natural gas"],
        desc="natural gas consumed for heating process boilers in cubic metres"),
    "water_withdrawal": dict(pillar="E", family="water", label="Water withdrawal",
        syn=["water withdrawal", "total water withdrawn", "water withdrawn", "freshwater withdrawal",
             "water drawn", "water abstraction", "total volume of water withdrawal", "water intake"],
        desc="total volume of water withdrawn from all sources in kilolitres cubic metres"),
    "water_consumption": dict(pillar="E", family="water", label="Water consumption",
        syn=["water consumption", "total water consumed", "water consumed", "water usage", "water use"],
        desc="total water consumed by the organisation in kilolitres cubic metres"),
    "water_discharge": dict(pillar="E", family="water", label="Water discharge",
        syn=["wastewater released", "effluent released", "wastewater discharge", "effluent discharged", "water released after treatment", "treated wastewater", "wastewater volume", "effluent volume", "water discharge", "water discharged", "effluent discharge", "wastewater discharged", "treated effluent discharged"],
        desc="volume of water discharged treated effluent wastewater"),
    "scope1_emissions": dict(pillar="E", family="emissions", label="Scope 1 GHG emissions",
        syn=["scope 1 emissions", "scope 1 ghg emissions", "scope 1 greenhouse gas emissions", "scope 1",
             "scope-1 emissions", "direct ghg emissions", "direct emissions", "scope i emissions"],
        desc="direct greenhouse gas emissions scope 1 from owned or controlled sources tCO2e"),
    "scope2_location": dict(pillar="E", family="emissions", label="Scope 2 emissions (location-based)",
        syn=["scope 2 location-based", "scope 2 (location-based)", "location-based scope 2", "location based scope 2",
             "scope 2 emissions location", "scope 2 location based emissions"],
        desc="indirect emissions from purchased electricity scope 2 location-based grid average tCO2e"),
    "scope2_market": dict(pillar="E", family="emissions", label="Scope 2 emissions (market-based)",
        syn=["scope 2 market-based", "scope 2 (market-based)", "market-based scope 2", "market based scope 2",
             "scope 2 emissions market", "scope 2 market based emissions"],
        desc="indirect emissions from purchased electricity scope 2 market-based contractual instruments tCO2e"),
    "scope2_emissions": dict(pillar="E", family="emissions", label="Scope 2 GHG emissions",
        syn=["scope 2 emissions", "scope 2 ghg emissions", "scope 2 greenhouse gas emissions", "scope 2",
             "scope-2 emissions", "indirect ghg emissions", "indirect emissions", "scope ii emissions"],
        desc="indirect greenhouse gas emissions scope 2 from purchased electricity tCO2e"),
    "scope3_emissions": dict(pillar="E", family="emissions", label="Scope 3 GHG emissions",
        syn=["scope 3 emissions", "scope 3 ghg emissions", "scope 3 greenhouse gas emissions", "scope 3",
             "scope-3 emissions", "value chain emissions", "other indirect emissions", "scope iii emissions"],
        desc="other indirect value chain greenhouse gas emissions scope 3 tCO2e"),
    "waste_generated": dict(pillar="E", family="mass", label="Total waste generated",
        syn=["total waste generated", "waste generated", "waste generation", "total waste produced",
             "total waste", "solid waste generated"],
        desc="total waste generated hazardous and non-hazardous in tonnes"),
    "waste_recycled": dict(pillar="E", family="mass", label="Waste recycled",
        syn=["waste recycled", "recycled waste", "waste diverted from disposal", "waste reused or recycled", "waste recovered"],
        desc="waste recycled reused or diverted from landfill in tonnes"),
    "hazardous_waste": dict(pillar="E", family="mass", label="Hazardous waste",
        syn=["hazardous waste", "hazardous waste generated"],
        desc="hazardous waste generated in tonnes"),
    "air_travel_pkm": dict(pillar="E", family="passenger_km", label="Business air travel (passenger-km)",
        syn=["business air travel", "air travel", "business travel by air", "flight travel", "air passenger-km"],
        desc="business travel by air in passenger kilometres scope 3 category 6"),
    "employee_commute_km": dict(pillar="E", family="km", label="Employee commuting distance",
        syn=["employee commuting distance", "employee commute distance", "commuting distance", "employee commuting"],
        desc="distance travelled by employees commuting scope 3 category 7 in kilometres"),
    # ---------------- Social ----------------
    "total_employees": dict(pillar="S", family="count", label="Total employees",
        syn=["number of staff", "staff on the payroll", "staff strength", "total employees", "total number of employees", "number of employees", "total workforce",
             "employee headcount", "headcount", "size of workforce", "size of your workforce", "people on payroll", "persons employed", "permanent employees", "total permanent employees", "employees on payroll"],
        desc="total number of employees workforce headcount"),
    "female_employees": dict(pillar="S", family="count", label="Female employees",
        syn=["female employees", "women employees", "number of women employees", "number of female employees",
             "women in workforce", "women workforce", "female workforce", "women employed", "women on payroll", "women on the company payroll", "number of women", "female staff"],
        desc="number of female women employees in the workforce"),
    "female_employee_pct": dict(pillar="S", family="percent", label="Female employees (%)",
        syn=["percentage of women employees", "women employees (%)", "female employees (%)", "% of women employees",
             "share of women in workforce", "gender diversity", "female representation", "percentage of female employees",
             "women as % of workforce", "proportion of women"],
        desc="percentage share of women female employees gender diversity ratio"),
    "ltifr": dict(pillar="S", family="rate", label="LTIFR",
        syn=["frequency rate of injuries", "injury frequency", "lost working time", "lost time injuries", "lost-time injuries", "injuries per million", "lost workday injury", "lti rate", "lost time injury rate", "ltifr", "lost time injury frequency rate", "lost-time injury frequency rate",
             "lost time injury rate", "injury frequency rate"],
        desc="lost time injury frequency rate per million hours worked safety"),
    "fatalities": dict(pillar="S", family="count", label="Work-related fatalities",
        syn=["fatal accidents", "fatal injuries", "fatal incidents", "lives lost", "work-related fatalities", "fatalities", "number of fatalities", "workplace fatalities", "work related deaths",
             "employee fatalities", "deaths due to work", "workplace deaths", "work related deaths", "deaths at work"],
        desc="number of work-related fatalities deaths safety incidents"),
    "training_hours": dict(pillar="S", family="hours", label="Training hours",
        syn=["skill development", "hours spent on training", "learning and development hours", "training provided to employees", "employee skill development", "training received", "hours of learning", "training hours", "total training hours", "hours of training", "employee training hours",
             "training man-hours", "learning hours", "hours of employee training"],
        desc="total hours of training provided to employees learning and development"),
    # ---------------- Governance ----------------
    "board_size": dict(pillar="G", family="count", label="Board size",
        syn=["seats on the board", "board seats", "number of board members", "board size", "total directors", "number of directors", "total number of directors", "directors on the board",
             "board strength", "board members", "size of the board", "board of directors comprises"],
        desc="total number of directors members on the board"),
    "independent_directors": dict(pillar="G", family="count", label="Independent directors",
        syn=["independent directors", "number of independent directors", "independent board members",
             "non-executive independent directors", "independent non-executive directors"],
        desc="number of independent directors on the board governance independence"),
    "women_directors": dict(pillar="G", family="count", label="Women directors",
        syn=["women serving as directors", "women serving on the board", "female directors on board", "women directors", "female directors", "number of women directors", "women on the board",
             "women board members", "female board members", "women on board"],
        desc="number of women female directors on the board gender diversity governance"),
    "corruption_incidents": dict(pillar="G", family="count", label="Corruption / bribery incidents",
        syn=["corruption incidents", "incidents of corruption", "bribery cases", "cases of bribery", "corruption cases",
             "confirmed incidents of corruption", "anti-corruption incidents", "bribery incidents"],
        desc="number of confirmed incidents of corruption or bribery ethics anti-corruption"),
    "data_breaches": dict(pillar="G", family="count", label="Data breaches",
        syn=["security breach", "privacy breach", "data leak", "data leaks", "cyber incidents", "cyber security breach", "breach of data", "personal data breach", "data breach incidents", "information security incidents", "data breaches", "number of data breaches", "cyber security incidents", "cybersecurity incidents",
             "data privacy breaches", "information security breaches", "data security incidents"],
        desc="number of data security privacy breaches cybersecurity incidents"),
    # ---------------- Business context (for intensity KPIs) ----------------
    "revenue": dict(pillar="G", family="currency", label="Revenue / turnover",
        syn=["revenue", "turnover", "total revenue", "revenue from operations", "net sales", "total turnover"],
        desc="total revenue turnover in INR crore million"),
    "production_volume": dict(pillar="E", family="mass", label="Production volume",
        syn=["output produced", "tonnes produced", "quantity produced", "products manufactured", "tonnes of product", "production quantity", "production output", "units produced", "manufactured quantity", "output of the company", "production volume", "total production", "production output", "products manufactured", "tonnes produced"],
        desc="total production volume output manufactured in tonnes"),
}

# Qualitative disclosures (policies/programmes) for yes/no and descriptive questions
POLICY_TOPICS = {
    "anti_corruption_policy": dict(pillar="G", label="Anti-corruption / anti-bribery policy",
        kw=["anti-corruption", "anti corruption", "anti-bribery", "bribery", "code of conduct", "ethics policy", "whistle"],
        desc="policy on anti-corruption anti-bribery ethics whistle-blower vigilance"),
    "human_rights_policy": dict(pillar="S", label="Human rights policy",
        kw=["human rights", "child labour", "forced labour", "freedom of association"],
        desc="human rights policy child labour forced labour"),
    "health_safety_policy": dict(pillar="S", label="Occupational health & safety policy",
        kw=["health and safety", "occupational health", "ohs", "iso 45001", "safety management", "ohsas"],
        desc="occupational health and safety management system policy"),
    "environment_policy": dict(pillar="E", label="Environmental / climate policy",
        kw=["environmental policy", "environment policy", "iso 14001", "environmental management", "climate policy", "net zero", "net-zero", "decarbon"],
        desc="environmental management climate change net zero policy ISO 14001"),
    "diversity_policy": dict(pillar="S", label="Diversity & inclusion policy",
        kw=["diversity", "inclusion", "equal opportunity", "non-discrimination"],
        desc="diversity equity inclusion equal opportunity policy"),
    "data_privacy_policy": dict(pillar="G", label="Data privacy / cybersecurity policy",
        kw=["data privacy", "cyber security", "cybersecurity", "information security", "iso 27001", "gdpr", "data protection"],
        desc="data privacy cybersecurity information security policy"),
    "water_management": dict(pillar="E", label="Water management / ZLD",
        kw=["zero liquid discharge", "zld", "water recycling", "rainwater", "effluent treatment", "water management", "etp"],
        desc="water management zero liquid discharge recycling effluent treatment plant"),
    "board_oversight": dict(pillar="G", label="Board oversight of sustainability",
        kw=["sustainability committee", "esg committee", "board oversight", "csr committee", "risk management committee"],
        desc="board committee oversight sustainability ESG governance"),
}

_STOP = set("the a an of in on for to and or is are was were be by with at as from that this which what how many much does do did "
            "has have had your our its it their company organisation organization please provide report state mention total number "
            "during year financial fy reporting period".split())


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]


def unit_family_of(unit: str) -> str | None:
    u = (unit or "").strip().lower().replace(".", "")
    for fam, (_, m) in UNIT_FAMILIES.items():
        if u in m and u != "":
            return fam
    return None


def normalise(value: float, unit: str, family: str) -> tuple[float, str] | None:
    """Convert value in `unit` to the canonical unit of `family`. None if incompatible."""
    canon, table = UNIT_FAMILIES[family]
    u = (unit or "").strip().lower().replace(".", "")
    if u in table:
        return value * table[u], canon
    if family in ("count", "rate") and u == "":
        return value, canon
    return None


def canon_unit(family: str) -> str:
    return UNIT_FAMILIES[family][0]
