# Contributing to WRAITH NR1

Pick one change to the renderer, D3D12 bridge, hardware panel or frame analysis tool. Open a pull request against `main` with a short description of the problem, the relevant source revisions and how you checked the result. Use **Oink City** or **the game** in examples and screenshots.

## Start small

- **Timing tools** — Run `python -B -m unittest discover -s tools -v` from the repository root. Add a small synthetic case for any change to frame selection or statistics.
- **Hardware panel** — Follow the [panel guide](overlay/PANEL.md). Inspect normal, long and unavailable readings using `--preview`. Check the toggle and foreground behavior on Windows.
- **Renderer** — Start with the exact [Native 18 revision](renderer/HUSTLER.md) and apply our patch. For changes to an embedded shader, rebuild its variants and test both HDR and SDR. Check the path with the optional pass disabled.
- **Neural bridge** — Follow the [provider contract](bridge/UPLIFT.md). Check missing-provider behavior, device ownership, temporal resets, resource states and fence ordering. Compare the typed UAV and copy paths at partial tile boundaries.

## Updating a patch

Use an isolated upstream checkout with automatic line-ending conversion disabled. Apply the current patch to the index, edit the sources and stage only the intended source paths. Keep regenerated shader bytecode outside the patch. Review `git diff --cached --stat` before exporting.

From that checkout use `git diff --cached --full-index --no-ext-diff --no-textconv --output=../candidate.patch HEAD`. Git writes the bytes directly. Validate the new patch against another clean checkout at the same revision using the component guide. Replace only the corresponding patch in this repository. Preserve upstream notices and document the date and substance of the change.

## Sharing results

For performance changes follow the [road-test method](BENCHMARKS.md). Include frame counts and capture duration, separate real from generated frames and report visual regressions. Say which checks you could not run.

Contribute only source or documentation you have the right to share. Exclude binaries, game assets, model files, saves, private logs, credentials and personal paths. Check the staged diff before submitting.
