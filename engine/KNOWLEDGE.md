# Engineering knowledge base (MedGas Architect v1.0)

Status legend: **E** extracted from the drawing · **C** calculated by formula · **I** inferred from evidence ·
**D** needs the engineer's decision.

## 1. Calculation (carried forward unchanged from v1.6 — Mohammed's approved answers, 2026-11-22)

| Rule | Source |
|---|---|
| One group = one valve box (AVSU). n per gas = the units that gas reaches behind the box | Q9, Q10 |
| Count every drawn unit; LDR: one unit per room; theatres: n = theatres the gas enters | Q11, Q5, workbooks |
| Department formulas (ward, treatment, radiology, critical, recovery, newborn, NICU, LDR, emergency, theatre) | approved_rules.json, Q1–Q8 |
| Upstream of AVSUs: sum of the zone flows | Mohammed's workbooks |
| Design length = drawn × 1.10 + 5 m per floor crossed + unit drop, rounded up | Q15, Q16, Q17 |
| Unit drop: bedhead outlet centre 1.5 m (pipes at 4.0 m), wall outlet 0.9 m, pendant 0 | Q16 + confirmed |
| Sizing: smallest diameter keeping the path within the limit, never narrower toward the source; minimum 12 / 15 (SA7) / 22 (VAC) mm | Q18 |
| Limits: 3 psi (O2, N2O, MA4, CO2), 5 psi (SA7), 50 mmHg (VAC); AGSS flow only | Q19, Q12 |
| Loss tables HTM 02-01 App. G A2/A3/A5 (CO2 on A2) | HTM + Mohammed. **Not yet checked against the printed pages (D)** |

**New in v1.0 (general physical consistency).** A section never carries less design flow than a section it
feeds. Reason: the approved SA7 rule is not monotonic (n=4 gives 875 L/min, n=5 gives 700 L/min). The section
is raised and an issue is recorded for the engineer (D: confirm the SA7 rule above 4 theatres).

## 2. Understanding (new general rules, each tested on synthetic floors)

| Rule | Basis | Status |
|---|---|---|
| Block family = name with exporter ids removed; symbols are classified per family, once | Revit exports give each instance its own block name (Royal: 46 beds, 46 names) | general, tested |
| An unread family with a patient-sized footprint is a *candidate* position. Geometry alone never confirms it | prevents silent loss when no agent answers | I → agent/engineer confirms |
| Furniture, patient and equipment blocks never form walls, whatever their layer | Royal: beds on a wall-pattern layer enclosed themselves | general, tested |
| Openings up to 1.3 m are closed as doors. A region still holding two different room names is re-segmented with wider closures (×1.4, ×1.85) | multi-scale segmentation | assumption (configurable) |
| A rectangle drawn with both diagonals is a shaft/void | Mohammed (2026-11-19) and drafting convention | general |
| A room label across a wall is never used. Association uses the region, then line of sight | mission 7.4 | general |
| Connection point = head end of the bed (short end with a wall within 1 m), 0.15 m off the wall face; a service symbol at the head end replaces it | RP-09 | general |
| A clinical room with no patient symbol gets one room-level *proposed* demand | Royal: theatres drawn without tables | I → engineer gives the count |
| A patient symbol in corridor / store / living room is *excluded* with its reason, never dropped | Royal: stretchers in corridors | D |
| Room labels and families no vocabulary reads go to the agent once per distinct text/family. Accepted answers are remembered per item | API economy | — |

## 3. Planning and routing

See ENGINEERING_ROUTING_PATTERNS.md and `config/routing_patterns.json` (RP-01 … RP-10). Mandatory: RP-01
(structure, envelope) and RP-02 (prohibited spaces). The rest are preferences or observations. Zones: one
department per floor, single linkage 30 m, at most 16 positions per AVSU (**assumption, D**). AVSU in
circulation nearest the zone.

## 4. Known limits (do not hide)

- Exploded (non-block) bed symbols are not read from vectors. The room gets a room-level demand, and the
  `locate_missed_elements` agent task exists but has not been run live.
- Concrete walls (as opposed to columns) are not identified unless they are on a structural layer.
- Corridors without a label are found by shape (long and narrow, or a large unlabelled open area). Some
  corridors are still read as rooms (Royal First floor west corridor; most of Al-Warith).
- Floors are aligned by column voting. A floor with fewer than 3 coincident columns (e.g. a roof) is not
  aligned and is flagged.
- Single riser. Multi-riser buildings need the project to give risers (not implemented beyond one).


## 5. Engineer's rules of 2026-12-05 (v3.1, `rules/engineer-rules.json` ENG-010..110)

| Rule | Machine form | Kind |
|---|---|---|
| No pipe over toilets, showers, drains/sewage rooms, dirty utility, waste, chemical rooms, lifts and lift shafts, water tanks/treatment, flammable stores | `route.forbidden_rooms` by room name (closed cells, red marker if crossed) | E (room names) |
| No pipe over wash basins and sinks | `route.forbidden_fixtures` by block name | E (blocks); loose-line basins: D |
| Never through a concrete column; concrete only at necessary crossings | verifier G6 (FAIL) and G7 (each wall crossing for authorisation) | C / D |
| Above drainage, apart from cables, own supports; golden rule | `note.design` (a plan cannot show them) | D |
| Starts: O2, MA4, N2O 12 mm; SA7, CO2 15 mm; VAC 15 mm; AGSS 22 mm | `sizing.start_diameter` | rule |
| VAC: 15 mm only on the pipe to the first split when it is 5 m or less; 22 mm otherwise; 28 mm beyond 5 beds; main 108 mm above 200 beds | `sizing.min_diameter` | rule (5–8 m: D) |
| O2 / MA4: 15 mm before the last pipe to a pendant or bed in theatres and critical care; main 42–54 mm above 200 beds | `sizing.min_diameter` | rule |
| N2O by theatres: 3 → 15, 4 → 22, 10 → 28, 30 → 35 mm; AGSS 28 mm on a line over 13 m; SA7 main 35–42 mm at 200 beds | `sizing.min_diameter` | rule (AGSS length: D) |
| AGSS wherever N2O; SA7 only in theatres and plaster rooms; usual rooms of N2O and CO2 | `check.gas_companion`, `check.gas_rooms` | check |
| Theatre pendant gases by speciality and role; unnamed speciality = general surgery | `terminal.theatre_pendants` | rule; role not written: D |

Superseded by these rules: the engine minimum of 22 mm for VAC on a final branch of 5 m or less (now 15 mm) and
of 12 mm for CO2 (now 15 mm). Sizes are minimums; HTM 02-01 pressure sizing still governs the final diameter.
Theatres count once per room in the flow formulas whatever the number of pendants (approved rule n = theatres).

Department of a marked unit: a department in the unit's name (NICU, ICU, LDR) > the unit type (pendant or column →
theatre, bridge → emergency) > the room's name > ward by default. When the unit type and the room's name disagree
the type stands and the conflict is flagged (evidence: the engineer's own drawing feeds surgical air to columns
standing in a region whose only department text is NICU).
