## TypeScript

- Dependencies through pnpm: `pnpm add <pkg>` (`-D` for tooling), tools run with `pnpm exec <tool>`; commit `pnpm-lock.yaml` with the change.
- Green for TypeScript is oxlint, prettier `--check`, `tsc --noEmit` and vitest (`scripts/check.d/5*`). Vitest's worker cap lives in `vitest.config.ts`, never a CLI flag, because wrappers like `ng test` reject it.
