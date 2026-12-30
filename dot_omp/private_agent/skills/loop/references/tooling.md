# Tooling

Every repo we work in uses [mise](https://mise.jdx.dev) for its tool versions and
its commands. This includes existing repos.

## Use the same task names

| Task | What it does |
| --- | --- |
| `setup` | Install the dependencies |
| `lint` | Lint, format, and type checks |
| `check` | What to run before a push: `lint`, then `test`. No containers |
| `test` | All tests that need no containers |
| `test:<suite>` | One suite, such as `test:unit` or `test:resilience` |
| `coverage` | The same tests as `test`, with your language's coverage report for Codecov |
| `build` | Build the app or image |
| `serve` | Run the app locally |

Leave out a task that doesn't apply. A library has no `serve`. Give each task a
`description`, so `mise tasks` explains the repo.

## Write mise.toml

```toml
[settings]
lockfile = true

[tools]
node = "24.22.1"

[tasks."test:unit"]
description = "Run the unit tests"
run = "npx vitest run"
```

- Run `mise lock`, and commit `mise.lock` with `mise.toml`.
- State each version once. If `go.mod` or `.nvmrc` already sets it, let mise read
  that file through `idiomatic_version_file_enable_tools`.
- CI, docs, and plans call the task. Don't copy the command behind it.
- To run one test, add its arguments after `--`:
  `mise run test:unit -- -t "returns the same report on retry"`.

## Add mise to an existing repo

Do this in its own small PR, before the feature.

1. Keep the `Makefile`, `justfile`, or `package.json` scripts. Don't rewrite the
   build.
2. For each name above that applies, add a task that calls what is there, such as
   `run = "make test"`. If `make test` also runs container tests, call the
   narrower command instead.
3. Move the versions from `.tool-versions` into `[tools]`, and delete that file.
4. Run each task, and check that it does the same as the old command.
5. Point CI and the docs at the tasks.

Put the tasks in `mise.toml` itself. `loop` doesn't read task files in other
folders. If a team owns the repo with you, ask before you change its CI.

## Set up several modules

In a monorepo, give each module its own `mise.toml`. In the root file, list the
modules:

```toml
monorepo_root = true

[monorepo]
config_roots = ["billing", "search"]
```

Then run a module's task from anywhere: `mise run //billing:test:unit`.

## Run it in CI

Install a pinned mise version, then the locked tools:

```sh
curl -fsSL https://mise.run | MISE_VERSION=v2026.12.16 sh
mise trust
mise install --locked
mise run check
```

Run each container suite in its own job, on a machine that has Docker.
