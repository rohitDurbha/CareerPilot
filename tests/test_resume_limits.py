"""Covers what the backend says about resumes it cannot use.

The hosted backend is a Vercel function, and Vercel refuses any request body
over 4.5 MB with its own 413 page before the backend sees it. The backend
keeps resumes under its own smaller limit so a visitor gets a reason they can
act on, and it explains a PDF with no text, which is what a scanned resume is.
"""

import io

import pytest

from conftest import FakeReader

RESUME_ROUTES = ["/match_openings", "/trigger", "/upload_resume"]


def post(backend, route, resume_bytes):
    data = {
        "keyword": "Data Analyst",
        "location": "Remote",
        "resume": (io.BytesIO(resume_bytes), "resume.pdf"),
    }
    return backend.app.test_client().post(route, data=data, content_type="multipart/form-data")


def test_the_limit_leaves_room_under_the_vercel_body_limit(backend):
    vercel_limit = 4_500_000
    assert backend.MAX_RESUME_BYTES <= 4_000_000
    assert backend.MAX_RESUME_BYTES < backend.app.config["MAX_CONTENT_LENGTH"] < vercel_limit


@pytest.mark.parametrize("route", RESUME_ROUTES)
def test_a_resume_over_the_limit_gets_a_413_with_a_reason(monkeypatch, backend, route):
    read = []
    monkeypatch.setattr(backend, "PdfReader", lambda f: read.append(f) or FakeReader(f))
    response = post(backend, route, b"%PDF-1.4" + b"0" * (backend.MAX_CONTENT_LENGTH_BYTES))

    assert response.status_code == 413
    assert response.get_json()["error"] == backend.RESUME_TOO_LARGE
    assert "4 MB" in backend.RESUME_TOO_LARGE
    assert read == []


@pytest.mark.parametrize("route", ["/match_openings", "/trigger"])
def test_a_resume_just_over_the_resume_limit_is_refused(monkeypatch, backend, route):
    read = []
    monkeypatch.setattr(backend, "PdfReader", lambda f: read.append(f) or FakeReader(f))
    response = post(backend, route, b"%PDF-1.4" + b"0" * backend.MAX_RESUME_BYTES)

    assert response.status_code == 413
    assert response.get_json()["error"] == backend.RESUME_TOO_LARGE
    assert read == []


def test_the_mock_backend_refuses_large_resumes_too(mock_backend):
    response = post(mock_backend, "/trigger", b"0" * (mock_backend.MAX_RESUME_BYTES + 1))

    assert response.status_code == 413
    assert response.get_json()["error"] == mock_backend.RESUME_TOO_LARGE


@pytest.mark.parametrize("route", RESUME_ROUTES)
def test_a_pdf_without_text_is_explained(monkeypatch, backend, route):
    monkeypatch.setattr(backend, "PdfReader", lambda f: FakeReader(f, text="  \n "))
    response = post(backend, route, b"%PDF-1.4")

    assert response.status_code == 400
    assert response.get_json()["error"] == backend.NO_TEXT_IN_PDF
    assert "scanned" in backend.NO_TEXT_IN_PDF


def test_a_normal_resume_still_goes_through(monkeypatch, mock_backend):
    response = post(mock_backend, "/trigger", b"%PDF-1.4" + b"0" * 1000)

    assert response.status_code == 200
