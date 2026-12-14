# An overlay step's tests stay standalone, with their own copies of test support

An overlay's check step imports code-layer files by a path from its own file, so its tests copy the step and those files into a scratch repo, where a project would hold them, and run it there. The code layer's test support (`template/code/scripts/tests/check_d_case.py`) runs a step in place from the code layer's own steps folder, so in the Starter, where each overlay is its own folder, it reaches neither the overlay's step nor its imports. Overlay tests therefore copy their own fixtures and fakes, and these are known duplicates of the code layer's test support: a reviewer leaves them be. Decided in spec #88 (claude-starter#95).

## Considered Options

- **Have overlay tests find the code layer's test support by walking up the folders**, as they already find the code layer's git sandbox: one copy of the scaffolding, but the shared support would still run the code layer's steps, not the overlay's, with no imports beside the step; making it copy a step and its imports into a repo would give the shared support a second mode for one caller.
