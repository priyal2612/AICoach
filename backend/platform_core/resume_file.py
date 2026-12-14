"""Extract plain text from an uploaded resume (PDF, DOCX or TXT), for AI Interview uploads and the host."""
import io

MAX_BYTES = 5 * 1024 * 1024


class ResumeFileError(ValueError):
    pass


def extract_text(name, data):
    if len(data) > MAX_BYTES:
        raise ResumeFileError("File is larger than 5 MB.")
    ext = (name or "").lower().rsplit(".", 1)[-1]
    try:
        if ext == "pdf":
            from pypdf import PdfReader
            text = "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(data)).pages[:10])
        elif ext == "docx":
            import docx
            d = docx.Document(io.BytesIO(data))
            text = "\n".join(p.text for p in d.paragraphs)
            for t in d.tables:  # many resume templates use tables for layout
                for row in t.rows:
                    text += "\n" + " | ".join(c.text for c in row.cells)
        elif ext in ("txt", "md"):
            text = data.decode("utf-8", errors="replace")
        else:
            raise ResumeFileError("Upload a PDF, DOCX or TXT file.")
    except ResumeFileError:
        raise
    except Exception as e:
        raise ResumeFileError(f"Could not read the file ({type(e).__name__}).") from None
    text = "\n".join(line.rstrip() for line in text.splitlines() if line.strip())
    if len(text.split()) < 30:
        raise ResumeFileError("Could not find enough text (is it a scanned image PDF?).")
    return text[:60000]
