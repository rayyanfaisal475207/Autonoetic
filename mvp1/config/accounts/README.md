# Account policy configuration

Read by the backend at runtime (and copied into the API image).

- `product-terms.json`: the current product terms (REQ-4.1-01). The server shows this text
  (`GET /api/v1/terms/product`) and records it, with its version, when an account is created
  or the terms are accepted again; it never takes the terms from the client. The text is the
  paragraphs joined by a blank line. Change `version` whenever the text changes: a client that
  shows an older version is refused with 412 and shows the new text.
- `common-passwords-10k.txt`: the common-password list the password policy refuses
  (REQ-4.1-02), SecLists' `Passwords/Common-Credentials/10k-most-common.txt` (10,001 lines), unchanged:
  one password per line. MIT licence, in `common-passwords-LICENSE.txt`; registered in
  `datasets/LICENCES.md`.
