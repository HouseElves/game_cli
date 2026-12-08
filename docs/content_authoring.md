# Authoring local content

Use the six synthetic files under `content/ridge_farm` as executable examples. Copy that directory to a private root outside the checkout, rename the directory, and edit the copy. Set `mission.id` and map identifiers consistently. Do not put published materials, private journals or private packs into Git. Use `ambushkit validate /private/root/my_mission` before `ambushkit play --pack-root /private/root` and `load my_mission`. Validation checks structure and references but does not prove playability.

| File | Required structure and role |
|---|---|
| map.yaml | id, orientation flat_top, offset odd_q, cols (single-letter columns), rows, default_terrain, default_elevation, hexes overrides, hexsides keyed A1\|A2, edges including friendly_entry and east_exit |
| mission.yaml | id, title, map, briefing, squad: squad.yaml, activation_levels, start_condition, conditions with hexes and rand_event, victory |
| squad.yaml | squad mapping counter letters to name, IN, PC, WS, MPA, DS, weapons, optional commander and clips |
| enemies.yaml | enemies mapping numeric activation IDs to letter, type, activation_vp, IN, PC, WS, MPA, DS, weapons, table, optional first_turn_para and clips |
| paragraphs.yaml | mission, enemy_action, enemy_move mappings from paragraph number to text and effects; optional sighting |
| tables.yaml | terrain, hexsides, stance_change_mp, crawl, ar_track, turn_order, fire (stand-in schema required even when using ranged) |
| ranged.yaml | Optional full replacement for src/ambushkit/ranged_defaults.yaml; not a partial patch |

Map terrain and hexside IDs must exist in tables. Mission hex entries are none, event, or `{para: 101, sighting: 1}`; movement references are hex labels, `{para: 811}`, or exit. Omitted references mean none. Random events use decimal two-dice sums 0–18. Every paragraph, condition, enemy and weapon reference must resolve. Enemy action columns use Condition numbers and S (self-preservation); each table partitions 0–9. AR placement partitions 0–9 for each IN. See original SPEC §§5–9, 14 and the synthetic YAML for concrete shapes. Use quoted ranges such as `"0-2"`. Avoid YAML duplicate keys and custom tags.

Effects are ordered lists of one-verb mappings. Mission examples: `goto: 104`, `pc_check: {mod: -1, success: [{goto: 104}]}`, `activation_check`, `activate: {enemy: 7, hex: E2, stance: crouch}`, `commence_rounds: {advantage: friendly}`, `condition: 2`, `stance`. Enemy examples: `move_via_card: {mode: evade}`, `if_friendly_in_sight`, `fire: {target: closest_in_sight}`, `clear_jam`, `at_end_of_round_if_unseen`, `remove_enemy: self`, `if_mode`, `move_to`, `end_movement`. Use existing examples and SPEC for parameter shapes. Manual paragraphs and simultaneous stack commands remain unsupported; avoid them in a playable pack. No arbitrary Python expressions or host code. Keep secret information in enemy paragraphs, not briefing or mission narration, which are displayed as authored. Cycles and runaway automatic execution have deterministic limits.

For ranged combat use supported weapon IDs pistol, semi, smg, BAR (rifle and bar aliases), and optionally per-weapon `clips`. Default three clips. Keep weapon profiles consistent with tables and the chosen resolver. Use `rules fire ranged` before squad setup. The game is not a verified recreation of any published game. Victory currently uses the implemented exit/condition semantics; arbitrary victory DSL and unrestricted mechanical skinning are not implemented. Validate and exercise your own private content locally; do not send private source data to the development model.
