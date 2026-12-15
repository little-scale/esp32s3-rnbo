# Random values at patch startup

The player executes Cycling '74's exported `random` implementation. RNBO
`random 14` produces **floating-point** values, unlike Max's integer `random`.
For integer note choices 1–14 use:

```text
loadbang → random 14 → trunc → + 1 → param note 1 @min 1 @max 14
```

Keep a `trunc` between the parameter and an integer `sel` if the parameter can
also receive fractional remote values. Similarly, use `random 2 → trunc → sel
0 1` for a two-way choice. Comparing the untruncated random value with exact
integers will almost always miss both outlets. `loadbang` makes one choice at
startup; a new bang is needed for each subsequent choice. Independent random
choices can repeat and do not guarantee unique notes across nodes.

See the [official random reference](https://rnbo.cycling74.com/objects/ref/random).

## Confirmed player seeding issue — 16 December 2026

The production loader currently supplies `0x12345678` to every module create.
The dynamic wrapper uses that value for RNBO's global generator and resets its
private sample clock to zero. The module's `clock()` fallback therefore also
returns zero during initialization. Generated objects combine this clock with
the global generator when initializing their individual random states.
Consequently, identical packages start with identical random sequences across
boards. This is a wrapper/loader integration issue, rather than a failure of
Cycling '74's generator.

A computer replay of the actual prepared SawChords export through the production
dynamic wrapper and allocator reproduced the reported lowest note:

| Module seed | `note` after startup | Selected frequency |
| --- | ---: | ---: |
| `0x12345678` (current player) | 1.15741515 | 164.813995 Hz |
| 12345 | 11.8245687 | 1186.65906 Hz |
| 45678 | 13.1841278 | 1582.21204 Hz |

The patch's `trunc` selects note 1 for the current player seed. These parameter
values remained unchanged over the five replayed audio blocks. The replay
overrode host `clock()` to zero to match module initialization; it did not link
the target's private libc or test Xtensa execution.

The required correction is to supply a fresh hardware-generated seed on each
production module load. Keep explicit fixed seeds in host/test runners for
repeatable checks, and preserve authored object `@seed` behavior. This needs a
player firmware update; rebuilding the same patch alone will not change the
current loader seed. No seed correction or hardware flash was made during this
investigation. After implementation, test repeated loads and several boards,
confirm that parameter changes still work, and check explicit object seeds.
Different boards may still legitimately choose the same note.
