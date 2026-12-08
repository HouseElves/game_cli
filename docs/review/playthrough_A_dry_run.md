# Playthrough A — independent paper dry-run

Source: unmodified `tests/fixtures/playthrough_A.txt` (line numbers below), SPEC and synthetic Ridge Farm YAML. No engine was executed. All 41 assertion lines are accounted for below; A contains no `!` lines. Hex geometry checked using the test-only LOS oracle. Interpretations remain subject to owner review.

## Dice ledger

| Consumption | Purpose | Reason / outcome | Remaining bank |
|---|---|---|---:|
| — | `gm dice` | enqueue 13 values | 13 |
| 1,1 | B enters B4 | sum 2, Condition 1 `rand_event` -> 101; mark B4 | 11 |
| 2 | A enters D3, 103 | PC 5 - 1 = 4, success -> 104 | 10 |
| 1 | R1 B awareness | PC 3; C4 sees E2; A D3 cannot see E2 | 9 |
| 7,4 | R1 initiative | Friendly override, B IN2 one, Q IN2 one; A unaware | 7 |
| 5 | R1 Q slot | first turn overrides action lookup -> 802; stub fire | 6 |
| 3 | R2 A awareness | PC 5, succeeds despite blocked LOS | 5 |
| 3,3 | R2 Event phase | sum 6 missing -> none, no marker | 3 |
| 9,8 | R2 initiative | A IN3 two, B IN2 two, Q IN2 two; Friendly advantage | 1 |
| 6 | R2 Q pass 1 | S column -> 804; no other dice | 0 |
| 9 (manual) | R2 Q pass 2 | Condition 1 -> 803, prone no-op | 0 |

Total 14 consumed (13 banked, one manual); no stub fire dice. At line 84, one Enemy Action Number remains requested. The two Friendly actions per pass are one per soldier; stance changes precede actions.

## Assertion-by-assertion trace

| Fixture line | Expectation | SPEC / synthetic content reason |
|---:|---|---|
| 23 | dice_remaining 13 | §6.6; §8.3 queue, no prior dice users. |
| 25 | mode setup | §8.1 `load`, `squad load`; before any entry. Setup-to-Operations transition implicit (Q14). |
| 30 | mode operations | §§5,6.1; entry at A3/A4, no entry slots. |
| 31 | at A A3 | §5 entry, A3 west edge. |
| 32 | stance A stand | §5 entry always standing. |
| 35 | para_read 101 | §§3,6.1–2,6.6; A4 SE -> B4; sum 2 -> 101. |
| 36 | event_marker B4 | §§6.1–2; hex-bound Event Check always marks. |
| 39 | sighting 1 | §§3,6.1; B4 NE -> C4; 102 marks sighting 1. |
| 42 | para_read 104 | §§3,6.1,6.3,7; A3 SE B3 NE C3 SE D3; 103 PC 2 ≤ 4 -> goto 104. |
| 43 | sighting 2 | §6.1; 104 marks sighting before effects. |
| 44 | mode rounds | §§6.5,7; 104 activates Enemy 7, commences Rounds. |
| 45 | round 1 | §6.5 commence; initial Round. |
| 46 | enemy Q active at E2 stance crouch | §7 activate; enemies.yaml id 7 -> Q; 104 placement. |
| 47 | vp 1 | §7 activate awards `activation_vp` 1 once. |
| 51 | aware B | §6.5 awareness R1; C4–E2 clear (§9); PC roll 1 ≤ 3. |
| 52 | unaware A | §6.5; D3–E2 blocked on both traces; no awareness die. |
| 53 | advantage friendly | §6.5 initiative override 104; still roll 7,4. |
| 54 | ar B one advantage | §6.5 placement; IN2, die7 -> one, Friendly advantage. |
| 55 | ar Q one disadvantage | §6.5 placement; IN2, die4 -> one, Enemy disadvantage. |
| 58 | log fire_declared B Q | §§7,8.2,14; B active in slot, Q active and in LOS; stub consumes none. |
| 60 | log fire_declared Q B | §§6.5–6.5.1,7,14; one Enemy slot die5; first-turn 802; crouch no-op, only B in sight. |
| 63 | round 2 | §6.5, Q still active after R1. |
| 64 | aware A | §6.5 R2 checks every unaware Friendly; roll3 ≤ 5. |
| 65 | advantage friendly | §6.5 R2 override expired; 9 > 8. |
| 66 | ar A two advantage | §6.5 IN3, die9 -> two. |
| 67 | ar B two advantage | §6.5 IN2, die9 -> two. |
| 68 | ar Q two disadvantage | §6.5 IN2, die8 -> two. |
| 71 | at A E3 | §§3,5; D3 NE -> E3 via plain slope, road MP1 ≤ 4. |
| 72 | not para_read_this_round 105 | §6.1 E3 entry references 105/sighting2; already marked by 104. |
| 79 | enemy Q at F1 stance prone | §§5,6.5.1,7,9; A E3 adjacent across crest -> S despite blocked LOS. Die6 ->804. Stand free, E2->E1 woods MP2 (B sees E1), 811 evade->F1 MP1; both friends lack LOS; paid prone MP1. |
| 80 | mp_spent Q 4 | §§5,6.5.1; 2+1+1, entire MPA4. |
| 84 | pending_dice 1 | §§6.5,6.6; pass-2 two/disadvantage Q still active at F1; bank exhausted. |
| 89 | enemy Q removed | §§6.5,7; die9, nonadjacent -> Condition1 803; prone no-op; R2 804 hook still live and unseen -> remove. |
| 90 | condition 2 | §§6.4,7; same 804 hook executes condition after removal. |
| 91 | mode operations | §6.5 end R2, no active Enemy remains. |
| 92 | unaware A | §6.5 return clears Friendly awareness. |
| 93 | para_read 109 | §6.4 delayed occupied-hex rechecks after Rounds; C4 none then E3 109. |
| 94 | dice_remaining 0 | §6.6 roll9 consumed immediately; 109 consumes none. |
| 99 | victory | §5, mission.yaml victory; A E3 SE -> F3, Condition2 no entry; east-edge exit. |
| 101 | at A F3 | §2 undo last player command `A exit`, replay preceding inputs. |
| 102 | not victory | §2 undo; no active Friendly exit in Condition2 on remaining timeline. |

## Outcome and caveats

No normative A expectation conflicts with the supplied synthetic data or the independent LOS fixture checks. The prose explanation for E3–F1 is incomplete: one nudged trace crosses E3|E2 crest; the other enters F2, higher than both endpoints. Both block. The fixture comment at line 78 is not a complete account of the geometry, but the expected outcome is correct. A assumes `squad load` leaves the game in setup, first entry switches to Operations, and Condition 2 rechecks happen after the final Enemy is removed; the last two assertions establish victory is derived from the replayed state. No changes made to A. This is a manual audit, not a successful playthrough or independent model review.
