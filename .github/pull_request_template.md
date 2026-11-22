## What changes

<!-- One or two sentences. Link the issue if there is one. -->

## How it was checked

- [ ] `uv run ruff check src tests scripts` and `uv run ruff format --check src tests scripts`
- [ ] `uv run pytest`
- [ ] If data or models changed: `uv run hdl data` passes its checks, and the results files are updated
- [ ] If the website changed: `npm test` and `npm run build` in `web/`

Command or browser check, expected result, actual result:

## Review

Reviewer: read the diff, run or watch the relevant check, and say what you verified before approving.
