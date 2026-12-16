"""Extract text in a short-lived process. No app configuration or DB access needed."""
import sys
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile


def paragraphs(data: bytes, pdf: bool):
    if pdf:
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 100:
            raise ValueError("Unsupported PDF")
        for page in reader.pages:
            yield page.extract_text()
    else:
        with ZipFile(BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 8 * 1024 * 1024:
                raise ValueError("Document too large")
            root = ElementTree.fromstring(archive.read(info))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        for paragraph in root.iter(ns + "p"):
            yield "".join(node.text or "" for node in paragraph.iter(ns + "t"))


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (5, 6))
    total = 0
    for part in paragraphs(sys.stdin.buffer.read(), sys.argv[1] == ".pdf"):
        encoded = (part.strip() + "\n").encode()
        sys.stdout.buffer.write(encoded[:128 * 1024 + 1 - total])
        total += len(encoded)
        if total > 128 * 1024:
            break
