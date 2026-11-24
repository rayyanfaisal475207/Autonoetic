# Git hooks

Local checks that apply the repository commit policy before a commit is created. The same rules run in CI (`.github/workflows/commit-policy.yml`), so a commit that slips past a hook is still rejected on push.

| Hook | Rejects |
|---|---|
| `pre-commit` | An author name that isn't listed in `.github/commit-authors.txt` |
| `commit-msg` | Claude/Anthropic co-author lines and any AI attribution ("Generated with …") |

Enable the hooks once per clone, from the repository root:

```powershell
git config core.hooksPath .githooks
```

Check your author name; it must be listed in `.github/commit-authors.txt`:

```powershell
git config user.name
```

The rules themselves live in `.github/scripts/commit-policy.sh`. See `mvp1/README.md`, section 10.
