# Password policy (REQ-4.1-02)

Every password the server hashes is checked first by `autonoetic/auth/passwords.py` (`hash_password`); today that is registration. The web form's hint describes the same rules.

A password is refused when it:

- is shorter than 12 characters;
- is one character repeated, or a straight run of letters or digits (`abcdefghijkl`, `123456789012`);
- is on the common-password list, or becomes a listed password once it is lowercased, digits and punctuation are taken off its ends, look-alike symbols are undone (`@`→`a`, `3`→`e`, `0`→`o`, `$`→`s` and so on), or a repeated word is reduced to one copy. So `P@ssw0rd2024!` and `dragondragon` are refused.

Breached passwords are not checked: that needs an online service, and none is used.

## The list and its licence

| File | What it is | Licence |
|---|---|---|
| `config/accounts/common-passwords-10k.txt` | SecLists `Passwords/Common-Credentials/10k-most-common.txt`, fetched 2027-01-01, unchanged (sha256 `68782d6a…50fdcce`) | MIT, Copyright (c) 2018 Daniel Miessler; the text is in `config/accounts/common-passwords-LICENSE.txt` |

The list is bundled data, not a package dependency, so the CI dependency licence scan (which reads `uv.lock` and `package-lock.json`) does not see it. It is recorded in the data licence register, `datasets/LICENCES.md`, and `tests/unit/test_account_policy.py` fails if the register row or the licence file is missing. The backend reads it from `config/accounts/` under the configuration root (`autonoetic/paths.py`; `/app/config` in the image), and `python -m autonoetic.paths` checks it is there. `AUTONOETIC_COMMON_PASSWORDS` overrides the file.

To replace the list, keep one password per line, record the new source and licence in the register and in this table, and run `tests/unit/test_account_policy.py`.
