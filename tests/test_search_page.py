"""Checks for the search page form in the Next.js app."""

from conftest import ROOT


def test_search_page_only_offers_pdf_resumes():
    # The backend reads resumes with a PDF reader, so offering Word files only
    # led to a failed search.
    page = ROOT / "meet" / "app" / "jobs" / "SearchClient.tsx"
    text = page.read_text(encoding="utf-8")
    assert 'accept=".pdf,application/pdf"' in text
    assert ".docx" not in text
