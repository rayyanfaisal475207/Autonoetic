# prompts

The versioned prompt files (MVP3 R1, REQ-4.22-14, SDS 6.3). Every word a model is sent lives
here, one folder per prompt ID (the ID the gateway records with each call), not in code. The
modules that build messages load these files and fill in the data.

* `<prompt id>/<part>.txt` or `.json`: a part of one or more versions (for example
  `grounded-answer/system-v3.txt`). A text file holds its text and one final newline, which is
  not part of the text.
* `manifest.json`: the SHA-256 of each file, and of the wording each (prompt ID, version) sends
  as rendered by `autonoetic/llm_gateway/prompt_catalog.py`. A file that does not match it stops
  the process when it is loaded.

## Changing a prompt

A version's wording never changes once it is on main: CI compares each version's hash with
main's manifest and fails if it differs. To change wording, add new files and a new version
(and its setting value), leave the old files as they are, then regenerate the manifest:

```
cd mvp1/services/backend
uv run python -m autonoetic.llm_gateway.prompt_catalog write
uv run python -m autonoetic.llm_gateway.prompt_catalog check
```

The bootstrap step (`autonoetic.db.bootstrap`) records the manifest's hash and every version in
the audit log at deployment (`prompts.deployed`), once per manifest.
