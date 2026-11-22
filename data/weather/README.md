# Weather

One typical-year weather file per climate zone of the UAE. Each villa is simulated with the weather,
site details and 0.4% cooling design day of its own station (`location` in the design schema).

| Zone (`location`) | Station | WMO | File stem |
|---|---|---|---|
| `abu_dhabi` | Abu Dhabi International Airport | 412170 | `ARE_AZ_Abu.Dhabi.Intl.AP.412170_TMYx.2011-2025` |
| `al_ain` | Al Ain International Airport | 412180 | `ARE_AZ_Ain.Intl.AP.412180_TMYx.2011-2025` |
| `al_dhafra` | Al Dhafra Air Base | 412162 | `ARE_AZ_Dhafra.AB.412162_TMYx.2011-2025` |
| `dubai` | Dubai International Airport | 411940 | `ARE_DU_Dubai.Intl.AP.411940_TMYx.2011-2025` |
| `sharjah` | Sharjah International Airport | 411960 | `ARE_SH_Sharjah.Intl.AP.411960_TMYx.2011-2025` |
| `ras_al_khaimah` | Ras Al Khaimah International Airport | 411840 | `ARE_RK_Khaimah.Intl.AP.411840_TMYx.2011-2025` |
| `fujairah` | Fujairah International Airport | 411980 | `ARE_FU_Fujairah.Intl.AP.411980_TMYx.2011-2025` |

Each stem has a `.epw` (8,760 hourly values, the EnergyPlus input) and a `.ddy` (design days; the
"Ann Clg .4% Condns DB=>MWB" day is used for the peak). SHA-256 fingerprints are in
`data/manifest.json` and in each simulation set's `manifest.json`.

- Source: Climate.OneBuilding.org (Lawrie & Crawley), TMYx 2011-2025, folder
  <https://climate.onebuilding.org/WMO_Region_2_Asia/ARE_United_Arab_Emirates/>; each file is the zip
  `<stem>.zip` in that folder.
- Licence: free for any use with attribution. Underlying data: NOAA NCEI Integrated Surface Database
  (US public domain) gap-filled with ERA5 reanalysis. Contains modified Copernicus Climate Change
  Service information.
- No UAE station sits at altitude, so villas in mountain areas are represented by Ras Al Khaimah and
  Fujairah, at the foot of the Hajar mountains.
