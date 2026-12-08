# CLI 0.1 reference

Run `ambushkit play --pack-root content`. Enter `load ridge_farm`, `rules fire ranged` (optional; default stub), `squad load`, `briefing`, `map`, then `A enter A3` and `B enter A4`. Use `help` for command syntax. A and B are counter identifiers, not names. Directions 1–6 are N, NE, SE, S, SW, NW. `A move 3 2` requests a two-step route. `A stance crouch` changes posture. `A fire Q aimed smg`, `A fire Q snap smg`, `A clear_jam smg`, `A done`, and `A exit` are action commands; legality depends on state. Select only eligible actors during Rounds. `status`, `look A`, `map`, `log` and `log 5` are read-only. `briefing` displays public mission text.

Manual dice are decimal 0–9. When prompted, enter `roll` followed by exactly the outstanding dice (e.g. `roll 1 1`). For automatic dice choose `dice rng 42` or `dice rng` for a generated seed; `dice manual` returns to manual mode. Percent checks consume two digits. `undo` restores the last logical action, including continuation dice. `save '/private/path/game.jsonl'` writes a journal; `resume '/private/path/game.jsonl'` restores it in a fresh session. Save while suspended is supported; resume over a suspended session is rejected. `quit` or EOF exits without autosave. GM commands are local debugging controls described in SPEC §8.3; reveal may disclose spoilers. Do not use GM controls during ordinary play.

## Machine protocol v1

Start `ambushkit machine --pack-root content`; write one UTF-8 JSON object per line on stdin, e.g. `{"command":"load ridge_farm"}`. Read exactly one JSON object per line on stdout. EOF ends the process. No prompts or banners on stdout. Commands use the same dispatcher as terminal/script play. Invalid requests return an error response; they do not terminate the stream. Responses contain:

| Field | Meaning |
|---|---|
| protocol | Integer 1 |
| ok, error | Acceptance boolean and nullable diagnostic |
| output | Human-readable query or administrative text |
| state | Player projection; includes soldiers, visible enemies, pending dice, eligible actors and terminal flags |
| board | Static geometry, null before load |
| briefing | Public title and text, null before load |
| events | Newly visible events, each with type, args and optional text |
| reset_log | If true, replace displayed history with events (e.g. undo) |

Clients must not infer hidden state or calculate rules. A pending request contains count and purpose; send the corresponding roll command. GM commands and arbitrary file-path save/resume are unavailable in machine mode. Local terminal supports them. Machine mode is not a network authorization boundary: use only trusted content roots, one process per session, and implement transport authentication and controlled persistence in Slice 9. No concurrency, resource-limit or complete spoiler-security guarantee. Rules revision remains slice7-v1.
