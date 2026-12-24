# Issue 576: deleting a user must save and erase

Loop: R-PIV (bug). Source: https://github.com/linardsb/email-hub/issues/576

## Root cause

| Metric | Value | Why |
|---|---|---|
| Severity | High | A "deleted" user keeps full access on REST, websocket and MCP, and their personal data stays. Workaround: `PATCH is_active: false`. |
| Complexity | Low | Four Python files, two generated SDK files, two new test files, no migration. |
| Confidence | High | Reproduced on Postgres through the real app. |

`UserRepository.delete` (`app/auth/repository.py`) ended in `flush()`. It was the only write in that repository that did not commit, and neither `AuthService.delete_user_data` nor `get_db` commits, so closing the session rolled the deletion back. The same method never overwrote the email, name or password hash, so a commit alone would have erased nothing and kept the unique email taken.

## Decision (owner)

Anonymise in place: overwrite email, name and password hash, set `deleted_at` and `is_active` false, keep the row, and commit. In the same change, replace the email in the prompt store's `created_by`.

## Changes

| File | Change |
|---|---|
| `app/auth/repository.py` | `erased_email(user_id)` owns the placeholder address. `UserRepository.delete` overwrites the personal fields and commits. |
| `app/ai/prompt_store.py` | `PromptTemplateRepository.replace_author(old, new)`, one update, no commit. |
| `app/auth/service.py` | `delete_user_data` keeps the original email, calls `replace_author`, then `repo.delete`, which holds the only commit. Docstring corrected. |
| `app/auth/routes.py` | Endpoint docstring says what happens. |
| `cms/packages/sdk/` | Regenerated: that docstring only. |
| `app/auth/tests/test_user_erasure.py` | Unit guard, runs in CI: everything is overwritten before the one commit. |
| `app/tests/test_user_erasure.py` | Postgres test through the API. CI does not run it: its `integration` job runs `test_tenant_isolation.py` only. |

## Not doing

Closing websockets already open at deletion (#578); MCP over HTTP failing on accepted requests (#577); updating `created_by` when `PATCH` changes an email; making `created_by` a `users.id` reference; the 30 s per-worker user cache; emails in log fields; `briefs.assignees` and free text; the CI workflow.

## Limits

- `created_by` holds the email as it was when the prompt was written, so rows written before an email change are not matched.
- Other workers can accept the user for up to 30 s (per-worker cache). A deleted admin could write a prompt row with the old email in that window.
- Users deleted before this fix were never deleted. Delete them again; `deleted_user_id` in the `auth.user_data_deleted` log events lists them.

## Validation

1. Both new tests fail on the unfixed code, then pass.
2. `uv run pytest -m integration app/tests` on a scratch Postgres.
3. `make check-full`, `make ci-fe`, and an SDK regeneration that leaves no diff.
