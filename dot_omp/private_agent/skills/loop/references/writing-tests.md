# Write the tests

First [pick the suite](verification.md#pick-the-suite).

## Before you change code

Run the tests that cover the behaviour. Note the command, the commit, the
result, and any test that already fails.

## See the test fail first

For new behaviour or a bug fix, write the test before the code. Run it, and check
that it fails because the behaviour is missing or wrong. A build error, a typo,
or a missing dependency doesn't count. Then write the code that makes it pass.

If the test passes before you write the code, it doesn't test the change. Fix the
test, or tell the user that the behaviour already exists.

For a refactor, the tests must pass before and after. If nothing covers the
behaviour, first add a test that passes on the current code.

## Name the test

Say what happens and when. Someone should understand a failure without opening
the test. Use the words of the behaviour criterion.

| Language | "A retry returns the same report" |
| --- | --- |
| Go | `TestRetryReturnsTheSameReport` |
| Kotlin | `retry returns the same report` |
| C# | `Retry_ReturnsTheSameReport` |
| Python | `test_retry_returns_the_same_report` |
| TypeScript | `it("returns the same report on retry")` |

Don't use names such as `TestReport2` or `testHappyPath`. Don't put `BC-1` in
the name, because every issue has a BC-1. The plan links the test to it.

## Pick the tool

Run our own code for real. Fake only what we don't run. You can combine tools:
to test a slow API, put Toxiproxy in front of WireMock.

| You need | Use |
| --- | --- |
| A database, queue, or cache | The real one, in Testcontainers |
| A third-party HTTP API | WireMock |
| A gRPC service we don't run | WireMock with its [gRPC extension](https://wiremock.org/docs/grpc/) |
| A slow, dropped, or cut connection | Toxiproxy |
| An error reply | WireMock, for both HTTP and gRPC |
| None of these can do it | A small stub server. Give the reason in the plan |

- For gRPC, run WireMock in a container and give it the descriptor file built from
  your `.proto` files. This works from any language. The `mocks/` folder in
  `solarwinds-cloud/protocommon` has an image with the shared protos.
- Pin every image version.
- Copy fake replies from the API's schema, docs, or recorded traffic.
- Leave working stub servers alone. Replace one when you change its tests.
- A fake can't prove that the live service works. Say so in the PR.
- Never send test traffic to production.

## Write the test

- Call the public API. Check what the caller gets: the reply, the error, the
  saved data, or the call that went out.
- Ask: if the behaviour breaks, does this fail? If I only refactor, does it
  still pass?
- Don't compute the expected value the way the code does. Write a fixed value
  from the spec or a worked example: `total([10, 5]) == 15`, not
  `total(prices) == sum(prices)`.
- Don't sleep to wait for something. Wait for the event. For timers, use a fake
  clock.
- Don't fail a test for being slow. CI machines are slow. Set an upper limit
  only when the limit is the requirement.
- If Docker or another dependency is missing, fail. Don't skip.
- Give each test its own data, and clean up after it.

## Test a failure

1. Show that it works.
2. Break it, and check that the test reached the fault.
3. Check that other traffic still works.
4. Fix it, and show that it recovers.

If a write can stop halfway, run it again from there. Check that nothing is
saved twice.

## Test overlap

Hold every request open until all of them have arrived, then release them. If
they never overlap, the test must fail. Check each reply and the final data.
