## Summary

<!-- What changes and why? Link the issue, for example "Closes #3". -->

## Verification

- [ ] `ruff check .`, `ruff format --check .` and `mypy` pass
- [ ] `pytest -m "not slow"` passes
- [ ] `pytest -m slow` passes (required when `board.py` changes)
- [ ] `chessaipro bench --depth 4` node counts before → after (search or evaluation changes):

## Notes for reviewers
