# Data models and interfaces

## Data models

Give each changed entity a heading with `New`, `Modified`, or `Removed` and
the exact type or table name. Show the relevant fields in fenced **Before**
and **After** blocks. Use the project’s language or schema syntax. Include
types, nullability, defaults, and constraints when they affect compatibility.
Show the invariant in the code or schema where possible. Name the component
that enforces it.

For a new entity, show the **After** block. For a removed entity, show the
**Before** block and explain the removal. If no model changes, write
`No changes.` under the section.

#### Modified `Tunnel`

**Before**

```go
type Tunnel struct {
    ID string `json:"id"`
}
```

**After**

```go
type Tunnel struct {
    ID        string `json:"id"`
    AuthzMode string `json:"authzMode,omitempty"`
}
```

- **Compatibility** Existing records omit `authzMode`. Read missing and empty
  values as `legacy`. Verify that older readers accept the optional field.
- **Invariant** The tunnel store returns a supported mode for every record.
  It applies the default on read and rejects unsupported modes on write.
- **Migration** No backfill is required.
- **Rollback** Older readers can read records written by the new version.

## Interfaces

Give each changed contract a heading with its exact name. Apply this to
exported functions, HTTP routes, gRPC methods, CLI options, and published events.
Show the old and new contract in fenced **Before** and **After** blocks. Use
the syntax a caller sees. Include visible error, payload, or default changes.
If the interface accepts external input, state where validation happens and
what a caller sees when input fails validation.

Start a new contract's heading with `New` and show the **After** block.
Start a removed contract's heading with `Removed` and show the **Before**
block and how callers move off it. If no interface changes, write `No changes.`.

#### `ResolveTarget`

**Before**

```go
func ResolveTarget(opts ResolveOptions) string
```

**After**

```go
func ResolveTarget(opts ResolveOptions) (string, error)
```

- **Breaking** Yes. Callers must handle the error return.
- **Consumers** 7 in-repo call sites. Cite the reference search and list the
  affected files. If consumers exist outside the repository, state what you verified.
