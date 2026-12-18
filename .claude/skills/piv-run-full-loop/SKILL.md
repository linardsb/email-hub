---
name: piv-run-full-loop
description: Autonomously develops a complete feature from priming through planning, execution, and commit by chaining the four core PIV-loop skills. Use when you want a full hands-off feature build from a single description.
argument-hint: [feature-description]
---

# End-to-End Feature Development

**Feature Description**: $ARGUMENTS

This skill chains the 4 core PIV-loop skills for autonomous feature development.

---

## Step 1: Prime - Load Codebase Context

Execute the priming workflow to understand the codebase.

Run the `prime-codebase` skill (`.claude/skills/prime-codebase/SKILL.md`).

---

## Step 2: Planning - Create Implementation Plan

Create a detailed implementation plan for the feature.

Run the `piv-plan-implementation` skill (`.claude/skills/piv-plan-implementation/SKILL.md`) with the feature description: **$ARGUMENTS**.

**IMPORTANT**: Note the feature name (and plan file path) that the planning step creates. You'll need it for the next step.

**STOP** if planning ends in a split proposal, or in a question marked `(blocks)` under its Open questions (a provider
seam that neither the ticket names nor the code has; a Default does not answer it). Report it and do not run Step 3.
Other questions carry a Default the build follows.

---

## Step 3: Execute - Implement the Feature

Implement the feature from the plan document.

Run the `piv-implement` skill (`.claude/skills/piv-implement/SKILL.md`) with the plan file path: `.agents/plans/[feature-name].md`.

(Use the feature name from Step 2.)

---

## Step 4: Commit - Save Changes

Create a git commit for all changes.

Run the `piv-commit` skill (`.claude/skills/piv-commit/SKILL.md`).

---

## Final Summary

After completing all 4 steps, provide:

### Feature Implementation Complete

**Original Request**: $ARGUMENTS

**Feature Name**: [feature-name from planning step]

**Steps Executed:**
1. Done: Prime - Codebase context loaded
2. Done: Planning - Plan created at `.agents/plans/[feature-name].md`
3. Done: Execute - Feature implemented and validated
4. Done: Commit - Changes committed to git

**Outputs:**
- Plan document: `.agents/plans/[feature-name].md`
- Files created/modified: [list]
- Tests added: [list]
- Commit hash: [hash]

**Open questions:** each one with the Default the build followed; mark each Default that does less than, or other
than, a line of the ticket, so the owner sees it before the PR.

**Next Steps:**
- Run the `piv-validate` skill, then the `piv-create-pr` skill (opens a DRAFT PR; only the user merges)
- Continue with next feature
