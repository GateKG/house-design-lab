# Weather

One typical-year weather file per climate zone of the UAE. Each villa is simulated with the weather
and site details of its own station (`location` in the design schema) and that station's 0.4% cooling
design day; Al Dhafra borrows Abu Dhabi's (below).

| Zone (`location`) | Station | WMO | File stem |
|---|---|---|---|
| `abu_dhabi` | Abu Dhabi International Airport | 412170 | `ARE_AZ_Abu.Dhabi.Intl.AP.412170_TMYx.2011-2025` |
| `al_ain` | Al Ain International Airport | 412180 | `ARE_AZ_Ain.Intl.AP.412180_TMYx.2011-2025` |
| `al_dhafra` | Al Hamra Auxiliary Airport (western coast, near Ruwais) | 412161 | `ARE_AZ_Al.Hamra.Aux.AP.412161_TMYx.2011-2025` |
| `dubai` | Dubai International Airport | 411940 | `ARE_DU_Dubai.Intl.AP.411940_TMYx.2011-2025` |
| `sharjah` | Sharjah International Airport | 411960 | `ARE_SH_Sharjah.Intl.AP.411960_TMYx.2011-2025` |
| `ras_al_khaimah` | Ras Al Khaimah International Airport | 411840 | `ARE_RK_Khaimah.Intl.AP.411840_TMYx.2011-2025` |
| `fujairah` | Fujairah International Airport | 411980 | `ARE_FU_Fujairah.Intl.AP.411980_TMYx.2011-2025` |

Each stem has a `.epw` (8,760 hourly values, the EnergyPlus input) and a `.ddy` (design days; the
"Ann Clg .4% Condns DB=>MWB" day is used for the peak). SHA-256 fingerprints of the `.epw` files and of
each region's design day are in each simulation set's `manifest.json`; runs made from now on also carry their design
day's fingerprint in their own record.

- Source: Climate.OneBuilding.org (Lawrie & Crawley), TMYx 2011-2025, folder
  <https://climate.onebuilding.org/WMO_Region_2_Asia/ARE_United_Arab_Emirates/>; each file is the zip
  `<stem>.zip` in that folder.
- Licence: free for any use with attribution. Underlying data: NOAA NCEI Integrated Surface Database
  (US public domain) gap-filled with ERA5 reanalysis. Contains modified Copernicus Climate Change
  Service information.
- No UAE station sits at altitude, so villas in mountain areas are represented by Ras Al Khaimah and
  Fujairah, at the foot of the Hajar mountains.

## Al Dhafra: Al Hamra's weather, Abu Dhabi's design day

Climate.OneBuilding has three stations in the western region: Al Hamra (on the coast near Ruwais, where
much of the region's housing is), Dalma (an island) and Buhasa (an inland oil field). Al Hamra is used.
Two things limit it:

- **It has no published design day.** It is not in the ASHRAE climate tables (its EPW header says
  `DESIGN CONDITIONS,0`), so its `.ddy` file has no "Ann Clg .4% Condns DB=>MWB" day.
- **Most of its hours are reanalysis fill.** Its EPW header lists the sources as "NCEI ISD/ERA5" over
  2012-2020. Station reports carry whole-degree temperatures and ERA5 fill does not: only May (49% of
  hours whole-degree) and July (68%) look like station reports, against 0-3% in the other ten months and
  45-63% in every month at Abu Dhabi. The filled months have smoothed days: mean daily range 5.0-8.6 C,
  against 8.7-12.0 C at Abu Dhabi, and the year averages 27.7 C, against 29.1 C at Abu Dhabi.

A design day derived from Al Hamra's own hours (the dry bulb exceeded in 0.4% of hours and its mean
coincident wet bulb, calibrated on the six stations with published days) came out at 42.9 C, about
1-2 C too mild because of the fill, which would have under-sized the AC. So `src/hdl/design_day.py`
gives Al Dhafra villas the published day of the nearest station that has one: Abu Dhabi International
Airport, about 225 km east on the same coast (45.2 C dry bulb, 23.0 C wet bulb, 21 August). Their yearly
heat still comes from Al Hamra's hours, the best record in the region, and is less certain than in the
other regions. Each simulation set's `manifest.json` records the design day every region used
(`design_day_source`, `design_day_sha256`).
