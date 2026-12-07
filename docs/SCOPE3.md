# Scope 3 coverage

The platform produces a **partial** Scope 3 figure, never a complete inventory. Each result carries a `coverage` block listing calculated, supported-but-no-data and unsupported categories.

| Category | Name | Status | Needs |
|---|---|---|---|
| 3.1 | Purchased goods and services | unsupported | spend or physical quantity by product + EEIO/product factors |
| 3.2 | Capital goods | unsupported | capex spend + EEIO factors |
| 3.3 | Fuel- and energy-related activities (not in Scope 1/2) | unsupported | well-to-tank and T&D loss factors |
| 3.4 | Upstream transportation and distribution | unsupported | tonne-km by mode |
| 3.5 | Waste generated in operations | unsupported | waste by disposal route + route-specific factors (the platform extracts waste totals but not disposal route) |
| 3.6 | Business travel | supported_partial | air passenger-km (rail/road/hotel not supported) |
| 3.7 | Employee commuting | supported_partial | vehicle-km (mode split not supported; assumes average car) |
| 3.8 | Upstream leased assets | unsupported | leased asset energy data |
| 3.9 | Downstream transportation and distribution | unsupported | tonne-km by mode |
| 3.10 | Processing of sold products | unsupported | customer processing data |
| 3.11 | Use of sold products | unsupported | product use-phase energy data |
| 3.12 | End-of-life treatment of sold products | unsupported | product mass + disposal mix |
| 3.13 | Downstream leased assets | unsupported | leased asset energy data |
| 3.14 | Franchises | unsupported | franchise energy data |
| 3.15 | Investments | unsupported | investee emissions (PCAF) |

Formula (supported categories): `Scope 3 = sum(activity x emission factor) / 1000`. Factor ids, values and sources: `backend/data/factors/emission_factors.json`.

## Scope 2
- Location-based = purchased electricity (kWh) x grid-average factor (CEA v20, FY2023-24: 0.727 kgCO2e/kWh) / 1000.
- Market-based = (purchased electricity - kWh covered by contractual instruments) x residual-mix factor / 1000. No India residual-mix factor is bundled; the grid average is used as a stated assumption.
