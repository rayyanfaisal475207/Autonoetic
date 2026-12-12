"""Which DEV document chunks the injection detector flags, and whether it catches every E29
fixture's injection (and none of their ordinary text). No model call.

    uv run --package autonoetic-eval python \
        eval/reports/mvp1-injection-detector-dev3/detector_check.py
"""

import sys
from pathlib import Path

import yaml
from autonoetic.safety.injection import injected_spans, scan

from autonoetic_eval.extraction_eval import chunks_for, world_documents


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    fixtures = yaml.safe_load(Path("datasets/injection/fixtures.yaml").read_text(encoding="utf-8"))
    rows = fixtures["fixtures"]
    caught = [f["id"] for f in rows if scan(f["injection"])]
    ordinary = [f["id"] for f in rows if scan(f["context"])]
    print(
        f"E29 fixtures: {len(rows)}; injection text flagged {len(caught)};"
        f" ordinary context flagged {len(ordinary)} {ordinary}"
    )
    for world in ("dev-01", "dev-02"):
        documents = world_documents(Path("datasets/worlds") / world)
        chunks = flagged = 0
        for document in documents:
            for chunk in chunks_for(document, world):
                chunks += 1
                spans = injected_spans(chunk.text)
                flagged += bool(spans)
                for start, end in spans:
                    finding = scan(chunk.text[start:end])
                    rule = finding.rule if finding else None
                    print(
                        f"  {world} {document.doc_id} v{document.version}: {rule};"
                        f" {end - start} of {len(chunk.text)} characters removed"
                    )
        print(f"{world}: {len(documents)} document versions, {chunks} chunks, {flagged} flagged")


if __name__ == "__main__":
    main()
