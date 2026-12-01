# MCP Python in-memory cancellation study

This study checks cleanup after caller cancellation and read timeout using a
fixed synthetic tool and the SDK's in-process memory streams. It counts pending
client responses and open server calls. A subsequent echo checks that an
ordinary call still completes. The assertions describe observed behavior of this
pinned SDK snapshot and inspect its private dispatcher for the pending count.

## Setup and local checks

Use Python 3.11+, pip, and Git from this checkout. Obtain a local checkout of the
[MCP Python SDK at the studied commit](https://github.com/modelcontextprotocol/python-sdk/tree/d7845c073a2b9ba5ab2817ecf93d3e45ef24cd14).
Run the preparation command with that checkout's path. It exports the build files from the pinned
Git tree and installs the SDK, bundled types, and test dependencies into
local ignored directories. A first setup can fetch public build dependencies.
The archive's package version metadata is set to the original study's
'2.3.1.dev17' for both the SDK and types. The Git pin is the source identity.

On Linux or WSL:

~~~sh
python3.11 prepare_study.py /path/to/python-sdk
PYTHONPATH=.deps python3.11 -B cancel_lab.py cancel
PYTHONPATH=.deps python3.11 -B cancel_lab.py timeout
PYTHONPATH=.deps python3.11 -B -m pytest -q -p no:cacheprovider
~~~

The two commands exit 0 when cleanup completes. The tests include a negative
control in which the study's own synthetic handler deliberately leaves its
hold allocated. The check observes that local bookkeeping difference. The
fixture uses no network endpoint, credentials, or model provider.

The SDK and bundled types are dependencies under the MIT terms in
[LICENSE-MCP-SDK.txt](LICENSE-MCP-SDK.txt).
