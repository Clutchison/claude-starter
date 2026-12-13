## TypeScript

- Dependencies through pnpm: `pnpm add <pkg>` (`-D` for tooling), tools run with `pnpm exec <tool>`; commit `pnpm-lock.yaml` with the change. Never `npm` or `npx` (`check.d/53-pnpm-only` fails on them in workflows and `package.json` scripts); a tool outside the lockfile runs with `pnpm dlx`.
- pnpm's version is `packageManager` in `package.json`; CI's `pnpm/action-setup` reads it (`check.d/51-package-manager`). Change the version there only, and a local pnpm 10 or later (or `corepack enable`) switches to it by itself.
- Green for TypeScript is oxlint, prettier `--check`, `tsc --noEmit` and vitest (`scripts/check.d/5*`). Vitest's worker cap lives in `vitest.config.ts`, never a CLI flag, because wrappers like `ng test` reject it.
