# lores~ constant-resonance cache correction

A native Max export of SawChords was rejected on the AMOLED after a detached
callback took 5,342 microseconds. The 44.1 kHz / 256-frame player permits 5,224
microseconds in this pre-activation check, reserving about 10% of the block for
the audio sink. The word “screen” in the rejection means the startup check.

The exported `lores~` compared a Double literal `0.9` with its cached RNBO
`number`, which is Float32 in this player. The stored Float32 approximation is
not exactly the Double value, so this condition remained true and recalculated
the coefficients for every sample—even when the cutoff did not change.

Normal native preparation now changes that comparison to `number(0.9)`. It
recognizes the generated method, number-typed cache, local copy, matching
constant assignment and final writeback. Comments/strings, ambiguous or changed
cache forms, other objects and exactly representable constants are retained.
The correction is idempotent, recorded in provenance and applied by default to
future native Max/Studio builds. The original Max patch/export is unchanged.
Rebuild and upload the package; this compiler correction needs no player update.

Coefficient math, recurrence, filter state, delays and scheduler precision keep
their exported expressions. There is no fast-math flag or global literal rewrite.

## Verification

A paired replay extracted the real exported filter method before/after the
single comparison change. It processed 262,144 identical input samples with
cutoff changes every eight blocks. All output Float32 bits matched; maximum
absolute difference was zero. Cosine and exponential calls each dropped from
262,144 to 128, matching actual cache invalidations.

The complete patch is not a deterministic A/B reference in this test: two runs
of the unchanged binary also differed with the same CLI seed. Its generated
random objects seed themselves using `systemticks()`. That comparison was not
used to claim numerical parity; the paired filter replay controls both state
and input explicitly.

On the updated 44.1 kHz AMOLED, the corrected patch passed admission and ran at
roughly 1.6–2.1 ms per callback (about 28–36% of the block), with an observed
2.463 ms peak (42.4%) during the recorded web/OSC/network checks. Deadline misses,
nonfinite samples and clipped samples remained zero. Its original compiled
drawing was retained in the final package, running at the requested 10% volume.

The rejected 5.342 ms is a detached DSP check; the later runtime readings include
PCM conversion. They are not identical benchmark stages, so no exact percentage
speedup or isolated on-device object cost is claimed. Listening and exhaustive
resonance/input-domain qualification were not part of this trial.

See the [verification record](../evidence/lores-cache-fix.json).
