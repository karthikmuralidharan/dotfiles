# Verification

Each test suite is a [mise task](tooling.md) named `test:<suite>`. The task is
the suite, so there is no other file to keep up to date.

## Pick the suite

Take the first row that fits the criterion.

| The criterion is about | Suite | The test must |
| --- | --- | --- |
| Logic inside one package | `unit` | Use a fake clock for timing |
| The shape of a public API | `contract` | Check against the published schema |
| A dependency that fails or slows down | `resilience` | Show recovery |
| Requests that overlap | `concurrency` | Prove that they overlapped |
| Matching another system | `compatibility` | Send both the same input |
| Speed or resource use | `benchmark` | Report numbers |
| Anything else a caller sees | `integration` | Start the app as production does |

These names mean the same in every repo. Add your own suite only when a real
dependency needs special setup, such as `privacy`.

## Lay out the files

In a new repo, keep unit tests where the language expects them. Put the rest in
`test/<suite>/`. In an existing repo, leave the folders alone, and
[name them in `mise.toml`](#add-a-suite).

- Create a suite when a criterion needs it. Don't add empty folders.
- Only the shared setup starts the app and its containers. Tests call it.
- Only `unit` tests may use private code.
- Run the same task locally and in CI.

## Add a suite

```toml
[_.suites]
resilience = "tests/faults"   # only if the folder isn't test/resilience

[tasks."docker:ready"]
description = "Fail if Docker is not running"
run = "docker info > /dev/null"

[tasks."test:resilience"]
description = "Check behaviour when a dependency fails"
depends = ["docker:ready"]
timeout = "10m"
run = "make test-faults"
```

- mise ignores `[_.suites]`. `loop` reads it to check that a test is in its suite.
- Put what the suite needs in `depends`. If it fails, the tests don't run.
- Never set `sources` on a test task. mise then skips it when the files are
  unchanged, and that looks like a pass. `loop` refuses it.
- In a monorepo, a suite belongs to the module whose `mise.toml` has the task.
  Write the module in the plan, such as `billing/resilience`.

## Start the app

Skip this if the tests start the app themselves. If they need a running app, add
these tasks beside `serve`:

| Task | What it does |
| --- | --- |
| `serve:ready` | Passes only when the app is ready, for example with `curl` |
| `serve:clean` | Optional. Removes what remains, such as containers |

`loop` runs `serve`, waits up to two minutes for `serve:ready`, runs the checks,
and stops the app. If `serve:ready` passes before that, an old copy is running,
and `loop` stops.

## Measure coverage

Use Codecov. Don't write a coverage script.

- Upload with the `solarwinds-cloud/swi-codecov-circleci-orb` orb. Use one flag
  per module.
- In a new repo, require 70% of changed lines and set no project target:

```yaml
coverage:
  status:
    project: off
    patch:
      default:
        target: 70%
```

- Add `codecov/patch` to `ci.requiredChecks` in `.loop/config.json`. The orb
  passes even when the upload fails, so a green CI job doesn't prove coverage.
