# Moving the libraries and actions on

`requirements.txt` says what the pipeline needs; `requirements.lock` holds the exact version and hash of every
library, and the workflows install only from the lock (`--require-hashes`). A release that was tampered with, or a
new one nobody looked at, cannot run beside the keys.

Once a month, or when Dependabot raises an alert:

    uv pip compile requirements.txt --generate-hashes --python-version 3.12 \
      --python-platform x86_64-manylinux_2_28 --only-binary :all: \
      --exclude-newer <two weeks ago>T00:00:00Z -o requirements.lock

then install it in a clean Python 3.12, run every file in `tests/`, and push. The two weeks leave time for a bad
release to be found and pulled. For the actions, look the commit of a tag up with
`git ls-remote https://github.com/actions/checkout refs/tags/v6` and put it in the workflow with the tag beside it.
