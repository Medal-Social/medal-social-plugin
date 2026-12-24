# ChatGPT and Codex

This folder holds the two files that OpenAI's plugin submission needs: `plugin.json` (listing, review cases and countries) and `mcp.json` (server address and sign-in settings). They become the root of the submission ZIP. The skills, logo and license are copied from the rest of the repository, so there is one copy of each.

## Build

```bash
python3 scripts/build_openai_zip.py
```

The script needs Python 3.9 or later and a git clone, because it packages only tracked skill files. It checks the package against OpenAI's documented rules, then writes `dist/medal-social-openai-<version>.zip`. Add `--check` to validate without building.

Our plugin already has its sign-in settings in OpenAI's portal, and the portal refuses a ZIP that declares them again. The script therefore leaves them out. Use `--with-auth` only when creating a new plugin, where OpenAI requires them.

Run the tests with `python3 -m unittest discover tests`.

It never uploads anything. A passing check is not approval by OpenAI, whose portal also scans the skills and the live server.

## Why these files are not in the repository root

OpenAI reads sign-in settings from `extensions` on the server entry in `mcp.json`. Version 1.0.0 of the Agent Plugins format, which OpenAI's documentation uses, does not allow that field, and clients that follow it must skip a server entry with unknown fields. A root `plugin.json` in this format also takes precedence over `.claude-plugin/plugin.json` in GitHub Copilot CLI. Codex CLI 0.171.0 also skips the server when this field is present, so use this folder for the submission ZIP only, not for local installs. Keeping the files here leaves Claude, Cursor and Copilot unchanged.

## Before submitting

- List only what the portal's tool scan shows. The existing connection asks for a fixed set of permissions without bookings, sites or Google Business hours, and the portal does not let a draft change it. OpenAI documents permission changes as an update to a published plugin, so add those features to the listing after that update.
- Keep `name` as it is. OpenAI assigned it to the existing plugin, and an update with another name is refused. People see `displayName`.
- Set the same release version here, in `.claude-plugin/plugin.json` and in `.cursor-plugin/plugin.json`.
- Select the verified developer identity in OpenAI's portal. It is Medal Social AS, and the directory shows that name whatever `developerName` says.
- Record a new demo video if the review cases changed. Upload it to the GitHub release for this version, and set `extensions["com.openai"].review.demo_recording_url` to that file.
- Run every review case in ChatGPT with the reviewer account first. The demo workspace needs a saved brand voice and Brand Center colours, or the email case is refused.
- Enter the reviewer login only in the portal. Never put it in this repository or the ZIP.

Sources: [submission](https://developers.openai.com/plugins/deploy/submission), [submission errors](https://developers.openai.com/plugins/deploy/submission-errors), [packaging](https://developers.openai.com/plugins/build/plugins), [Agent Plugins 1.0.0](https://github.com/agentplugins/agent-plugins-spec/blob/main/spec/1.0.0.md), [Copilot CLI plugins](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference).
