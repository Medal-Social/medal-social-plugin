# Contributing to the Medal Social plugin

Thanks for your interest! Fixes to the skills, host guides and package metadata are welcome.

## Development

There is nothing to install or compile. The files are JSON and Markdown, and any scripts use only the Python standard library.

- Check the Claude package with `claude plugin validate .`.
- Keep the version the same in every `plugin.json`.
- Test tool behavior in a demo workspace, never in a workspace with real customers.

## Conventions

- Use [Conventional Commits](https://www.conventionalcommits.org/) for pull request titles, such as `fix(skills): keep the approved preview`.
- Describe only behavior that works today. A passing package check is not proof that a host was tested.
- Never commit credentials, tokens, reviewer logins or customer data.

## Branching

Create `feat/<topic>` or `fix/<topic>` from `main` and open a pull request. Checks must pass and every review thread must be resolved before merging.

## Reporting issues

Use GitHub issues for reproducible problems. For anything security-sensitive, follow [SECURITY.md](SECURITY.md).
