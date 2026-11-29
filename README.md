# DirectFunded PropBot

Research project for automated futures trading under direct-funded account rules, with the objective of sustainable net cash payouts.

## Status

Offline feasibility research only. No trading system, provider selection, account purchase, or live/paper execution is approved or implemented in this repository.

## Development workflow

- ChatGPT coordinates research and reviews evidence; Cursor implements and tests in isolated branches.
- Use draft pull requests and reproducible tests. Do not merge or deploy automatically.
- Keep the existing production trading project separate and untouched.
- No additional development spending or paid agent overages without explicit owner approval.
- Review the outstanding feasibility study before starting overlapping work.

## Synthetic prototype

[docs/synthetic-prototype.md](docs/synthetic-prototype.md) describes an offline walker over invented prices. It does not place orders. A rank in that document is a pipeline check on synthetic paths, not a reason to buy an account. The checker it uses is the unmerged schema 1.1 validator.

## Public repository boundary

Only explicitly approved public-safe materials belong here. Do not upload proprietary strategy source, private research reports, account information, credentials, provider correspondence, restricted market data, or production configuration. Keep sensitive work in an authorized private workspace. Ignore rules are a precaution, not a security guarantee.

See [AGENTS.md](AGENTS.md) for agent constraints.
