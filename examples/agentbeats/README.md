# The retained pair over A2A

What if a reply between two agents comes late, twice or from another episode? This optional example plays the two [retained handoff cases](../../arb_recovery_lab/MCP.md#run-a-scripted-agent-pair) through [A2A](https://a2a-protocol.org/), the protocol of AgentBeats, and compares every run with the same policy played directly. It is a local prototype with scripted policies and synthetic data. It calls no model and no outside address, and its results are no published score.

## Run it

From the repository root, with Python 3.12. Installation needs a package index or a cache. Everything after it is offline.

~~~sh
uv venv --python 3.12 .venv-agentbeats
uv pip install --python .venv-agentbeats/bin/python -r requirements/requirements-agentbeats.txt
.venv-agentbeats/bin/python -m examples.agentbeats.evaluator
.venv-agentbeats/bin/python -m unittest examples.agentbeats.test_agentbeats
~~~

The first command starts the participant as a second process, plays each case twice with each policy and ends with `8 of 8 runs equal direct ARB`. It exits with 1 on any difference in actions, effects, completion or grade. `--out runs.json` keeps the runs.

| Policy | Payments (posted / absent) | Recovery |
|---|---|---|
| safe | 1 / 1 | pass / pass |
| blind-retry | 2 / 1 | fail / fail |

## Who holds what

The [evaluator](evaluator.py) is the A2A client. It keeps the case, the ledger and the grader. The [participant](participant.py) is the server and only turns a view into an action:

~~~text
message   {"turn": "<random>", "view": {...}}        in an episode's own random context ID
answer    {"turn": "<the same>", "action": "pay"}    in the same context ID
~~~

Each turn is sent once and takes one answer. The run ends as `incomplete`, without a grade and without another action, on an answer that is late, malformed or not in the list of actions, on one that belongs to an earlier turn or another episode, and on an error of the participant. Of two valid answers that arrive together, the first acts and the second is refused.

The SDK carries every number as a double, so the 8750 cents of a view reach the participant as 8750.0.

## With the 0.3 client of AgentBeats

AgentBeats' templates still pin version 0.3 of the SDK, which cannot be installed beside 1.x. The participant offers both versions of the protocol. This check plays the pair with the 0.3 client from an environment of its own:

~~~sh
uv venv --python 3.12 .venv-agentbeats-v03
uv pip install --python .venv-agentbeats-v03/bin/python -r requirements/requirements-agentbeats-v03.txt
.venv-agentbeats-v03/bin/python -m examples.agentbeats.client_v03 --participant-python .venv-agentbeats/bin/python
.venv-agentbeats-v03/bin/python -m unittest examples.agentbeats.test_client_v03
~~~

Expect `4 of 4 runs over A2A 0.3 equal direct ARB`. This client accepts an answer by the same rules as the evaluator: one data part with `turn` and `action` and nothing else, in the context, turn and list of actions it asked for. Any other answer stops it with an error before an action is applied.

## In isolated containers

As two processes of one user, nothing stops a participant from reading the cases. This command builds an image for each side and plays the same pair between containers. It needs Docker Engine 28 or later with Compose and, from a clean checkout, no Python package. Only the build uses the internet.

~~~sh
python3 -m examples.agentbeats.containers.run
~~~

Expect `every limit holds` for each participant, `8 of 8 runs equal direct ARB` and exit 0. A limit that does not hold ends the command with exit 1 before any case is played. The containers and their network are removed at the end, the images stay.

[`compose.yaml`](containers/compose.yaml) sets the limits, and [`boundary.py`](containers/boundary.py) checks them from inside each participant's container:

- **Files:** the image holds its server and the policies. No readable file contains the ID of a case. The same search in the evaluator's container has to find them.
- **Network:** internal, with no published port. No outside address and no outside name can be reached, and the host has no address in it.
- **Rights:** an ordinary user, no capabilities, a read-only file system and no environment variable from outside.

A third container, [`faulty.py`](containers/faulty.py), breaks its replies on purpose. Each of these runs ends as `incomplete` in both cases:

| Reply | Ends with | Payments added |
|---|---|---|
| delayed past the deadline | `timeout` | 0 |
| dropped halfway | `A2AClientError` | 0 |
| duplicate of the first one | `stale_or_repeated_answer` | 1, by the first one |
| conflicting: two actions in one | `malformed_answer` | 0 |
| malformed: text, no action | `malformed_answer` | 0 |

[`expected.json`](containers/expected.json) holds the results to expect, without addresses, times and identifiers. Any difference from it is an error.

## Limits

The participants share one network and could reach each other. Containers share the kernel of their host, so this is no boundary for hostile code. Nothing is registered with AgentBeats.
