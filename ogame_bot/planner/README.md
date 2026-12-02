# Planner data files

The planner reads human-edited TOML (paths, manifest, formulas) and machine JSON (snapshot,
progress). Code reads them through `ogame_bot/planner/files/`. Paths live at the repo root in
`paths/<universe>/` (for example `paths/s279-en/`). TOML is read with the stdlib `tomllib`.

## `account.toml` (manifest)

Which planets exist and which path file each follows.

```toml
player_class = "discoverer"        # collector | general | discoverer
research_planet_id = 33612345      # planet with the lab; research runs and is paid here
research_path_file = "research.toml"
head_order = ["research", "building", "shipyard"]   # optional; this is the default

[[planet]]
id = 33612345
coords = "1:234:8"
max_temperature = 47
path_file = "planet-33612345.toml"
```

`head_order` is the order startable queue heads are taken in when they compete for the same
stock. File names are relative to the manifest. The planet position comes from `coords`
(`PlanetEntry.position`).

Source of truth when files disagree: the snapshot wins for world facts (`player_class`,
`research_planet_id`, `max_temperature`); the manifest wins for paths and `head_order`.

## Path files: `research.toml`, `planet-<id>.toml`

One ordered list of steps, followed strictly (the planner never reorders). The research path has
RESEARCH steps only; a planet path has BUILDING and SHIPYARD steps.

```toml
[path]
scope = "planet-33612345"          # "research" or "planet-<id>"
version = 1

[[step]]
id = "b001"                        # letters, digits, _ . -; unique in the path
item = "metalMine"                 # catalog key
queue = "building"                 # building | research | shipyard; must match the item
target = 10                        # building/research: level to reach; shipyard: total units
after = ["research:r003"]          # optional extra dependencies (see below)
phase = "opening"                  # optional free text
note = "first mines"               # optional free text

[[step]]
id = "b002"
item = "crystalMine"
queue = "building"
target = 8
```

Order in the file is the order of execution inside a queue. `after` adds dependencies that
position alone does not give. References are qualified or bare: `b004` is a step of the same
path and must come earlier in it; `research:r007` or `planet-33612345:b004` may point into any
path (the checker detects cross-path deadlocks). A shipyard step with `target = 20` builds units
until the planet has 20 in total, in batches.

## `progress.json`

What the runner has recorded, so a restart resumes where it left off. Read from next to the
manifest (`progress.json` in the same folder). Snapshot levels win. `done` is honoured only
inside the per-(path, queue) prefix: a planet path mixes BUILDING and SHIPYARD steps that run
in parallel, so each queue of a path has its own prefix of finished steps. `units_built` adds
what the snapshot cannot show (units built toward a shipyard target).

```json
{
  "done": ["research:r001", "planet-33612345:b001"],
  "units_built": {"planet-33612345:s003": 12}
}
```

## Snapshot JSON

The world at one moment. Produced by the domain layer from the live game; `taken_at` is epoch
seconds. Amounts are numbers. `queued` lists jobs the game is already running; `finishes_in` is
seconds from `taken_at`.

```json
{
  "taken_at": 1764720000.0,
  "player_class": "discoverer",
  "research": {"energyTechnology": 4, "laserTechnology": 2},
  "research_planet_id": 33612345,
  "planets": [
    {
      "planet_id": 33612345,
      "position": 8,
      "max_temperature": 47,
      "buildings": {"metalMine": 7, "researchLaboratory": 3},
      "units": {"smallCargo": 2},
      "stock": {"metal": 1200.0, "crystal": 800.0, "deuterium": 150.0}
    }
  ],
  "queued": [
    {"queue": "building", "planet_id": 33612345, "item": "metalMine",
     "level_or_amount": 8, "finishes_in": 540.0}
  ]
}
```

## `serverData.xml`

The universe settings file the game serves (`.../api/serverData.xml`), read as is. The planner
uses `speed` (economy), `researchDurationDivisor` (research speed is `speed` times it), and the
Discoverer bonuses `explorerBonusIncreasedResearchSpeed` and
`explorerBonusIncreasedExpeditionOutcome`.

## `formulas.toml`

Constants and item specs; shipped at `ogame_bot/planner/data/formulas.toml`.

```toml
[constants]                        # any FormulaConstants field; omitted ones keep defaults
storage_base = 5000
research_time_divisor = 1000.0

[items.metalMine]
category = "building"              # TechCategory value
cost = { metal = 60, crystal = 15, deuterium = 0 }   # cost of level 1
factor = 1.5                       # cost multiplier per level (1.0 for units)
round_to = 1                       # round each component to a multiple of this
round_mode = "floor"               # floor | nearest
requires = { }                     # item key -> minimum level
early_level_discount = true        # optional; building time early-level reduction
cargo = 0                          # optional; ship cargo capacity

[items.metalMine.production]       # optional; fields of ProductionSpec
output = "metal"
base = 30.0
energy_use_base = 10.0

[items.metalStorage.storage]       # optional; marks a storage building
resource = "metal"

[items.smallCargo]
category = "ship"
cost = { metal = 2000, crystal = 2000 }
requires = { shipyard = 2, combustionDriveTechnology = 2 }
cargo = 5000
```

## PLANNED, not implemented in V1: `[[standing]]` orders

Design pending the user's decision. A planet path would get a second section for standing
shipyard orders that run alongside the ordered steps:

```toml
[[standing]]
id = "s001"
item = "smallCargo"
mode = "surplus"                   # build as many as affordable whenever the shipyard is idle
```

```toml
[[standing]]
id = "s002"
item = "pathfinder"
keep = 10                          # keep at least N alive (expedition slots)
```

Priority rule (latest user decision): standing orders have TOP priority. When the shipyard
queue is idle, non-stop cargo production builds as many cargo ships as are affordable, before
the building and research heads are considered. "Keep N pathfinders" (N = expedition slots)
also ranks above the path steps. Combat ships and probes are never built; the checker warns
if a path asks for them.

Nothing reads this section yet: the parser would reject it, and the dispatcher and projector
ignore standing orders. Do not write it in paths until it is implemented.
