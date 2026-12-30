"""Converts a drafted .docx letter to PDF and optionally signs it.

Two signature tiers, matching the spec:
  - "image": a scanned signature image, embedded directly into a copy of the
    docx (see core.docx_builder.embed_signature_image) right after
    "Sincerely," before conversion -- so it lands in the right spot
    regardless of letter length, rather than guessing PDF coordinates.
  - "certificate": a real PKCS#12-based cryptographic signature via pyhanko,
    for anything needing audit-trail integrity.

Docx->PDF conversion is platform-dependent:
  - On Windows, drives the locally installed Microsoft Word via COM
    automation (docx2pdf) -- unchanged from local single-machine use.
  - Everywhere else (the Linux cloud deployment target, which has no Word),
    shells out to LibreOffice headless instead.
Either way this only affects the *generated PDF*; the drafted .docx itself
is a completely standard file editable in Word (or anything else) regardless
of which converter produced the PDF.
"""

import sys
from pathlib import Path

GENERATED_DIR = Path(__file__).resolve().parent.parent / "data" / "generated"
SIGNED_DIR = GENERATED_DIR / "signed"


def convert_docx_to_pdf(docx_path: Path, output_pdf_path: Path | None = None) -> Path:
    docx_path = Path(docx_path)
    pdf_path = Path(output_pdf_path) if output_pdf_path else docx_path.with_suffix(".pdf")
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    if sys.platform == "win32":
        _convert_via_word(docx_path, pdf_path)
    else:
        _convert_via_libreoffice(docx_path, pdf_path)

    if not pdf_path.exists():
        raise RuntimeError("Docx-to-PDF conversion reported success but no PDF was produced.")
    return pdf_path


def _convert_via_word(docx_path: Path, pdf_path: Path) -> None:
    import pythoncom
    from docx2pdf import convert

    # docx2pdf drives Word via win32com without initializing COM itself.
    # That's implicitly fine on a plain script's main thread, but fails with
    # "CoInitialize has not been called" when run from a worker thread --
    # which is exactly what Streamlit's ScriptRunner uses to execute each
    # page script, rather than the process's main thread.
    pythoncom.CoInitialize()
    try:
        convert(str(docx_path), str(pdf_path))
    except Exception as e:
        raise RuntimeError(
            "Docx-to-PDF conversion failed. This uses Microsoft Word via COM automation, "
            f"so Word must be installed and closed/idle. Underlying error: {e}"
        ) from e
    finally:
        pythoncom.CoUninitialize()


def _convert_via_libreoffice(docx_path: Path, pdf_path: Path) -> None:
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as tmp_dir:
        # -env:UserInstallation gives this conversion its own throwaway
        # profile directory, so a concurrent/lingering soffice process can't
        # hit a profile-lock error against a previous run.
        profile_dir = Path(tmp_dir) / "lo_profile"
        out_dir = Path(tmp_dir) / "out"
        out_dir.mkdir()
        cmd = [
            "soffice",
            "--headless",
            "--norestore",
            f"-env:UserInstallation=file://{profile_dir.as_posix()}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(docx_path),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except FileNotFoundError as e:
            raise RuntimeError(
                "Docx-to-PDF conversion failed: LibreOffice ('soffice') is not installed or not "
                "on PATH on this server."
            ) from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError("Docx-to-PDF conversion timed out after 120s (LibreOffice headless).") from e

        produced = out_dir / (docx_path.stem + ".pdf")
        if result.returncode != 0 or not produced.exists():
            detail = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(f"Docx-to-PDF conversion failed via LibreOffice. {detail}")
        produced.replace(pdf_path)


def sign_with_certificate(
    pdf_path: Path,
    cert_path: Path,
    cert_password: str,
    output_path: Path,
    signer_name: str = "",
) -> Path:
    """Applies a real cryptographic PDF signature using a PKCS#12 certificate."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers

    pdf_path, cert_path, output_path = Path(pdf_path), Path(cert_path), Path(output_path)

    signer = signers.SimpleSigner.load_pkcs12(
        pfx_file=str(cert_path),
        passphrase=cert_password.encode("utf-8") if cert_password else None,
    )
    if signer is None:
        raise RuntimeError(
            "Failed to load the signing certificate -- check that the file is a valid "
            ".pfx/.p12 and that the password is correct."
        )

    meta = signers.PdfSignatureMetadata(
        field_name="RegulatoryLetterSignature",
        reason="Regulatory letter approval",
        name=signer_name or None,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(pdf_path, "rb") as inf:
        # strict=False: PDFs produced by Word/docx2pdf commonly use hybrid
        # cross-reference sections, which pyhanko's strict mode rejects.
        w = IncrementalPdfFileWriter(inf, strict=False)
        out_stream = signers.sign_pdf(w, meta, signer=signer)
    with open(output_path, "wb") as outf:
        outf.write(out_stream.getbuffer())
    return output_path


def export_and_sign(
    docx_path: Path,
    signature_method: str,
    signature_image_path: str = "",
    signature_cert_path: str = "",
    cert_password: str = "",
    signer_name: str = "",
) -> Path:
    """Full pipeline: docx -> pdf -> (optionally) signed pdf, saved under data/generated/signed/."""
    from core.docx_builder import embed_signature_image

    docx_path = Path(docx_path)
    # Always named after the original letter, even when an intermediate
    # (image-embedded) docx copy is what actually gets converted below.
    intermediate_pdf_path = docx_path.with_suffix(".pdf")

    conversion_source = docx_path
    temp_docx_path = None
    if signature_method == "image" and signature_image_path:
        temp_docx_path = GENERATED_DIR / f"_tmp_signed_{docx_path.name}"
        embed_signature_image(docx_path, signature_image_path, temp_docx_path)
        conversion_source = temp_docx_path

    try:
        pdf_path = convert_docx_to_pdf(conversion_source, output_pdf_path=intermediate_pdf_path)
    finally:
        if temp_docx_path is not None:
            temp_docx_path.unlink(missing_ok=True)

    SIGNED_DIR.mkdir(parents=True, exist_ok=True)
    final_path = SIGNED_DIR / pdf_path.name

    if signature_method == "certificate" and signature_cert_path:
        return sign_with_certificate(
            pdf_path, Path(signature_cert_path), cert_password, final_path, signer_name=signer_name
        )

    final_path.write_bytes(pdf_path.read_bytes())
    return final_path
