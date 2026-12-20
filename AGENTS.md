# Family Voice development

Keep the iPhone path standard-library only, one-shot and single-writer. Preserve upstream attribution. Never commit real exports, media, credentials, personal metadata or signed URLs. Use synthetic fixtures and mocked Yoto endpoints. Keep card identity checks fail-closed and originals durable. No automatic heard inference from stops or skips.

Use Python 3.12 and requirements-dev.txt. Before committing run Ruff format check, Ruff check, mypy, coverage run -m unittest and coverage report --fail-under=75. Audit dependency changes. Refresh the README badge after measuring coverage. Track physical checks separately in HARDWARE.md.

After the initial main bootstrap, use topic branches and pull requests. Require verify and audit checks before merge. Never bypass repository protections. Avoid installing or activating services on Pi-hole hosts without verified headroom.
