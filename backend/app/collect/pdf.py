"""Text of an official PDF: guidelines and calls are often published only that way.

Pages are marked ("Page 3") so a quote can be found again, and columns that the
layout keeps apart are joined with `` | `` like the cells of a web table. A
scanned document has no text to quote; it is reported as unreadable, never guessed.
"""

import io
import re

PDF_TYPE = 'application/pdf'
PARSER_PDF = 'pdf-text/1'
MAX_PAGES = 80
SCANNED_BELOW = 40  # characters per page


class UnreadablePdf(ValueError):
    pass


def pdf_text(payload: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.constants import UserAccessPermissions
    try:
        reader = PdfReader(io.BytesIO(payload))
        if reader.is_encrypted and not reader.decrypt(''):
            raise UnreadablePdf('the PDF is protected by a password')
        if reader.is_encrypted and not reader.user_access_permissions & UserAccessPermissions.EXTRACT:
            raise UnreadablePdf('the publisher does not permit text to be taken from the PDF')
        if len(reader.pages) > MAX_PAGES:
            raise UnreadablePdf(f'the PDF has {len(reader.pages)} pages; at most {MAX_PAGES} are read')
        pages = [page.extract_text(extraction_mode='layout') or '' for page in reader.pages]
    except UnreadablePdf:
        raise
    except Exception as error:  # a damaged file can fail anywhere inside the library
        raise UnreadablePdf(f'the PDF could not be read ({type(error).__name__})') from error
    if sum(len(re.sub(r'\s', '', p)) for p in pages) < SCANNED_BELOW * max(1, len(pages)):
        raise UnreadablePdf('the PDF holds no text; it is probably a scan')
    lines = []
    for number, page in enumerate(pages, 1):
        lines.append(f'Page {number}')
        lines += [re.sub(r' {3,}', ' | ', line.strip()) for line in page.splitlines() if line.strip()]
    return '\n'.join(re.sub(r'[ \t]+', ' ', line) for line in lines)


__all__ = ['PARSER_PDF', 'PDF_TYPE', 'UnreadablePdf', 'pdf_text']
