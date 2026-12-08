"""A normalized email as a parsed document, so it is chunked and cited like any upload.

The canonical text is: the subject as a heading; one header paragraph (From, To, Cc and the
date in UTC; never Bcc); then the new body text, paragraph by paragraph. Quoted earlier
messages are not part of it: they are evidence of the message they came from, and indexing
them again would count one statement twice.
"""

from autonoetic.email.model import AddressRole, IdentityObservation, NormalizedEmail
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument, make_block


def _addresses(observations: tuple[IdentityObservation, ...], role: AddressRole) -> str:
    return ", ".join(
        f"{o.display_name} <{o.address}>" if o.display_name else o.address
        for o in observations
        if o.role == role
    )


def header_paragraph(message: NormalizedEmail) -> str:
    lines = []
    for label, role in (("From", AddressRole.FROM), ("To", AddressRole.TO), ("Cc", AddressRole.CC)):
        if value := _addresses(message.observations, role):
            lines.append(f"{label}: {value}")
    if message.sent_at is not None:
        lines.append(f"Date: {message.sent_at.strftime('%Y-%m-%d %H:%M')} UTC")
    return "\n".join(lines)


def to_parsed_document(message: NormalizedEmail) -> ParsedDocument:
    candidates: list[Block | None] = [
        make_block(BlockKind.HEADING, message.subject, level=1),
        make_block(BlockKind.PARAGRAPH, header_paragraph(message)),
    ]
    candidates += [
        make_block(BlockKind.PARAGRAPH, paragraph) for paragraph in message.body.split("\n\n")
    ]
    blocks = tuple(block for block in candidates if block is not None)
    return ParsedDocument(blocks=blocks, warnings=message.warnings)
