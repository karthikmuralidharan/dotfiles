# Verification

Each repo has one `verification-harness.json` at its root. In a monorepo, give
each module its own. Commit the file, so everyone uses the same setup.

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
`test/<suite>/`, and shared setup in `test/harness/`. In an existing repo, leave
the folders alone and set their paths in the file.

- Create a suite when a criterion needs it. Don't add empty folders.
- Only the shared setup starts the app and its containers. Tests call it.
- Only `unit` tests may use private code.
- Give each suite one command. Run the same command locally and in CI.

## Write the file

`loop setup` writes a first version. Paths and commands start from the folder
that holds the file.

```json
{
  "suites": {
    "unit": { "run": "make test-unit" },
    "resilience": {
      "path": "test/resilience",
      "run": "make test-resilience",
      "needs": "docker info"
    }
  },
  "setup": "npm ci",
  "timeoutSeconds": 1800,
  "protectedPaths": ["test/harness/**"]
}
```

| Setting | Use |
| --- | --- |
| `path` | Folder of the suite. Only `unit` can leave it out |
| `run` | Command that runs the whole suite |
| `needs` | Command that must pass first. If it fails, the result is `BLOCKED`, not a skip |
| `setup` | Installs dependencies in a temporary worktree |
| `timeoutSeconds` | Limit for each check. The default is 1800 |
| `protectedPaths` | More files that only a human may merge |
| `app` | [How to start the app](#start-the-app), if the tests don't start it |

If a repo has several modules and no file at its root, write the module in the
plan, such as `billing/resilience`.

## Start the app

```json
"app": {
  "launch": "./scripts/start.sh",
  "doctor": "curl -fsS http://localhost:8080/healthz",
  "cleanup": "./scripts/clean.sh",
  "readySeconds": 120
}
```

`loop` runs `launch`, waits until `doctor` passes, runs the checks, and stops the
app. If `doctor` passes before the launch, an old copy is running, and `loop`
stops. Use `cleanup` for what remains, such as containers.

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
