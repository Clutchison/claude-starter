// The worker cap lives here, not in a `--maxWorkers` flag, because wrappers
// such as `ng test` reject that flag. Capped so parallel worktrees' checks
// share the machine. A new project has no tests yet; that passes.
export default { test: { maxWorkers: 4, passWithNoTests: true } };
