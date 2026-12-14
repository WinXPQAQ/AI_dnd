# SRD 5.2.1 M1 kernel

Use `kernel.from_seed(seed, DEFAULT_RULES)` for the authored Ruin Cellar format.
Use `kernel.new_state(actors, grid)` for standalone rules tests. Save the whole
returned state as JSON. Ruleset metadata and the official source checksum and
attribution are in `compendium.SOURCE`. The seed for `dice.SeededRng` belongs to
the server and must stay outside the save projection and model inputs.

- `resolve(state, Command(...), rules, rng)` accepts an already authorized command.
  Commit the returned state and request receipt atomically before publishing
  `committed` or `pending` responses. The client receives the pending ID and legal
  options, while the serialized continuation stays server-side. Store one
  request ID for each decision. A matching retry in the current revision
  returns the original result facts. A later retry leaves the current state
  intact and emits no old events. `trace.duplicate` identifies both cases.
- `state["actors"][id]` uses `pos` (5-ft integer grid coordinates), `zone`,
  `hp`, `max_hp`, `temp_hp`, `slots` (string level keys), `conditions` (IDs)
  and `resources` (`action`, `bonus`, `reaction`, `movement_ft`). The actor's
  `concentration` is an ID into `effects`. Read `encounter.order`,
  `encounter.index`, `encounter.scores`, and `encounter.round` for initiative.
- `enter_turn_based()`, `exit_turn_based()` and `end_turn()` manage the pace.
  A tactical `move` takes either `to=[x,y]` or a list of adjacent cells in
  `path`. `combat_maneuver` accepts `dash`, `disengage`, or `dodge`.
  `attack` takes `target` and `weapon_id`. `cast_spell` takes `spell_id`,
  optional `slot_level`, and `target`, `targets`, or `pos` as appropriate.
  Reply to an interrupt using `respond(pending_id, option_id)`.
- Fixed spell DCs come from the caster and Compendium. Free-standing ability
  checks and saves take `check_id` from the authored `state.checks`; the command
  never supplies a DC or a roll. `public_facts()` should consume committed
  events from the adjudicator. A rolled attack is not a damage event.
- The optional Mage Hand module contributes only a draft. The reducer supplies
  grid queries, Magic action payment, checks, clock/position expiry and the
  commit receipt. If the module is absent, Mage Hand remains catalog-only.

The tactical slice uses 5-ft Chebyshev distance, explicit impassable cells and
edges, per-cell cover and obscuration, and a deterministic initiative ID
tie-break. It includes ten executable core spells plus the optional Mage Hand
integration. The Compendium tables are a curated subset of SRD 5.2.1. Full
character building, additional monster traits, rest, and the broader action
and spell catalog are outside this encounter slice.

Run from `backend`:

```sh
python -m pytest -q
```

The new guards cover JSON reloading of an opportunity attack and Shield,
declining Shield and resolving concentration, repeated requests and stale
permissions, reach and total cover, one slotted spell per turn, teleportation,
and a shared area-damage roll with resistance and immunity.
