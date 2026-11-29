# Project Kalaga: notes for Claude Code

Several agents (Claude Code and Freebuff/Codebuff chats) work on this
repository at once. **Before starting any task, read
[docs/agent-handoff.md](docs/agent-handoff.md)** (the rules, the setup the
user plays, and who is doing what), and update its table when you start and
when you finish.

Most important rules: one game process at a time; don't build in
`D:\VIctory-RDNA` while its `victory.exe` runs; push straight to `main` after
`git pull --rebase` and `python -m unittest discover -s tests`; the frame is
GPU-bound (see the handoff file before optimising anything).
