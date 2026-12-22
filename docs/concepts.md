# Concepts

accordant-agents coordinates several agents that share one state. Each agent owns the
constraints it is responsible for. Rules find violations in the shared state. A coordinator
routes each violation to the agent that owns it, and re-runs that agent until the rules pass
or a round limit is reached. Every step is deterministic, except the agents' own work. The
library itself has no randomness and no network.

## The pieces

**State** is a plain dict. Agents read it and return a mapping of the keys they want to
change. The coordinator merges those updates into the next state. Keys should belong to one
agent, so two agents never write the same key in the same round.

**Agent** is anything that has a `name`, an `owns` set of constraint types, and an async
`run(state, inbox)` that returns a mapping of updates. Agents may call models, call services,
or compute. The coordinator does not care how. An agent that wants a model declares a `model`
attribute, and the model registry resolves it (see [model-map.md](model-map.md)).

**Constraint type** is a name such as `budget_breach` or `change_freeze`. Each constraint type
has exactly one owning agent. The coordinator checks this when it is built, and raises
`OwnershipError` for a type with no owner or with several.

**Rule** is a function from state to a list of `Conflict`. It must return only conflicts of the
type it was registered for, otherwise the run raises `RuleError`. Rules read state only and
should not change it.

**Conflict** is a frozen record of one violation: its `type`, the `agents` involved, and
`evidence` (the facts that show the violation). Its `severity` is informational and does not
affect identity.

## Fingerprints and identity

Each conflict has a `fingerprint`, which is the SHA-256 of a canonical JSON form of its type,
its sorted agent set and its evidence. Strings are trimmed, have whitespace runs collapsed and
are casefolded, so `"Checkout"` and `" checkout "` match. Floats are rounded, and lists are
sorted, so the order of evidence items does not change the fingerprint. Severity is left out.

The fingerprint is how the library recognises the same conflict across rounds, and how it
removes duplicates within a round. Two rules that find the same violation produce one
conflict. The same violation from a rule and from hybrid detection is also deduplicated.

## The coordination loop

1. **Round 1.** Every agent runs concurrently against one snapshot of the state. Their updates
   are merged in registration order. For a key that several agents write, the last one in
   registration order wins.
2. **Detection.** Each rule runs over the merged state. Conflicts are collected and deduplicated
   by fingerprint.
3. **Routing.** Each conflict goes to the owner of its type. The owner's inbox gets one
   message per conflict, carrying the type, agents and evidence.
4. **Re-run.** Depending on the mode, only the owners that received conflicts run again
   (`targeted`), every agent runs with the conflicts (`full_rerun`), or every agent gets one
   critique message (`broadcast`).
5. **Repeat** from detection until no conflicts remain, or `max_rounds` is reached. The default
   is 3 rounds, and round 1 counts.

If at least `escape_threshold` distinct agents are flagged in a round (default 3), the
coordinator re-runs every agent. This is the escape hatch, and it is recorded as an event.

A run returns a `RunResult`. It holds the final state, the number of rounds, the conflicts and
re-runs of each round, and a lifecycle summary.

## Lifecycle

`LifecycleTracker` follows each fingerprint across rounds. Every conflict is `new` when it
first appears, `persisting` while it stays open, `resolved` when it disappears, and `reopened`
if it returns after being resolved. `ConvergenceSummary` reports open conflicts per round, the
first round with no open conflicts (`converged_round`), and whether the run converged.

## Hybrid detection (optional)

Some violations are hard to write as rules. `HybridDetector` lets a model propose candidate
conflicts as strict JSON. A deterministic validator then confirms or rejects each candidate. A
malformed reply is rejected as a whole, and a candidate with no validator is rejected. Only
confirmed conflicts reach the coordinator, through `Coordinator(hybrid=...)`. Each hybrid
constraint type still needs an owner.

## Determinism

With the same agents, rules and initial state, and deterministic agents, a run produces the
same rounds, conflicts, re-runs and fingerprints. The library's own steps add no randomness.
Models are the exception. Their replies vary unless they are fixed, which is why the examples
ship scripted models for offline runs and tests.

## When to use it

Use accordant-agents when several agents must agree on a shared plan and the agreement can be
stated as checks on the plan. Good cases are itineraries, schedules, budgets and runbooks. It
is not a general agent framework. It does not decide what agents should do, and it does not
manage conversations.
