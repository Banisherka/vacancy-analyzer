"""Проверки веб-интерфейса и пересчёта статистики."""

from __future__ import annotations

import json
import socket
import threading
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from vacancy_analyzer.exceptions import VacancyInputError
from vacancy_analyzer.web import Handler, analyze_file, parse_settings, parse_upload

EXAMPLE = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"


def _multipart(name: str, data: bytes, field: str = "file") -> tuple[str, bytes]:
    boundary = "test-boundary-42"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return f"multipart/form-data; boundary={boundary}", body


def test_parse_upload_returns_name_and_bytes() -> None:
    content_type, body = _multipart("вакансии.csv", b"title,city\nDev,Kazan\n")
    assert parse_upload(content_type, body) == ("вакансии.csv", b"title,city\nDev,Kazan\n")


def test_parse_upload_requires_file_field() -> None:
    content_type, body = _multipart("vacancies.csv", b"x", field="other")
    with pytest.raises(ValueError, match="нет файла"):
        parse_upload(content_type, body)


def test_parse_upload_rejects_empty_file() -> None:
    content_type, body = _multipart("vacancies.csv", b"")
    with pytest.raises(ValueError, match="файл пуст"):
        parse_upload(content_type, body)


def test_parse_upload_rejects_truncated_body() -> None:
    content_type, _ = _multipart("vacancies.csv", b"title,city\n")
    truncated = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.csv"\r\n\r\ntitle,city'
    with pytest.raises(ValueError, match="не полностью"):
        parse_upload(content_type.replace("test-boundary-42", "b"), truncated)


def test_parse_upload_rejects_plain_body() -> None:
    with pytest.raises(ValueError, match="формой"):
        parse_upload("text/csv", b"title,city")


def test_analyze_file_returns_default_report() -> None:
    report = analyze_file("example_vacancies.csv", EXAMPLE.read_bytes())
    assert (report["total"], report["accepted"], report["matched"]) == (6, 5, 5)
    assert report["rejected"]["duplicate"] == 1
    assert report["groups"][0] == {"key": "Москва", "vacancies": 2, "value": 185000.0}
    assert report["top_skills"][:2] == [["python", 5], ["sql", 4]]
    assert (report["group_by"], report["metric"], report["sort"]) == ("city", "median", "count")


def test_analyze_file_applies_settings() -> None:
    report = analyze_file(
        "example_vacancies.csv", EXAMPLE.read_bytes(),
        parse_settings({"group_by": "company", "metric": "count", "filters": {"city": "Москва"}}),
    )
    assert report["matched"] == 2
    assert report["groups"] == [{"key": "ООО Ромашка", "vacancies": 2, "value": None}]
    assert report["group_label"] == "компания"
    assert report["filters"]["city"] == "Москва"


def test_analyze_file_reports_bad_columns() -> None:
    with pytest.raises(VacancyInputError, match="обязательные колонки"):
        analyze_file("bad.csv", b"id,notes\n1,text\n")


def test_analyze_file_uses_uploaded_name_in_errors() -> None:
    with pytest.raises(VacancyInputError) as caught:
        analyze_file("мои вакансии.csv", b"id,notes\n1,text\n")

    message = str(caught.value)
    assert "мои вакансии.csv" in message
    assert "Temp" not in message
    assert "upload.csv" not in message


def test_analyze_file_rejects_empty_bytes() -> None:
    with pytest.raises(VacancyInputError, match="файл пуст"):
        analyze_file("empty.csv", b"")


@pytest.mark.parametrize(("payload", "message"), [
    ({"group_by": "salary"}, "разрез"),
    ({"metric": "sum"}, "показатель"),
    ({"sort": "name"}, "сортировка"),
    ({"top": 0}, "от 1 до 100"),
    ({"top": 1.5}, "целым числом"),
    ({"top": True}, "целым числом"),
    ({"limit": 101}, "от 1 до 100"),
    ({"filters": {"salary_min": "abc"}}, "числом"),
    ({"filters": {"salary_min": "1e5"}}, "числом"),
    ({"filters": {"salary_max": -1}}, "отрицательным"),
    ({"filters": "city"}, "объектом"),
])
def test_parse_settings_validates(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_settings(payload)


@pytest.mark.parametrize("payload", [[1, 2], "settings", 5, None])
def test_parse_settings_rejects_non_mapping(payload: Any) -> None:
    with pytest.raises(ValueError, match="Настройки должны быть объектом"):
        parse_settings(payload)


def test_parse_settings_keeps_empty_filters() -> None:
    settings = parse_settings({"filters": {"city": "  ", "salary_min": ""}})
    assert settings.filters.is_empty()


@pytest.fixture
def server() -> Any:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{int(httpd.server_address[1])}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def _post(url: str, body: bytes, content_type: str) -> tuple[int, dict[str, Any]]:
    request = Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
    try:
        with urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def _upload(server: str, name: str, data: bytes) -> dict[str, Any]:
    content_type, body = _multipart(name, data)
    status, payload = _post(server + "/analyze", body, content_type)
    assert status == HTTPStatus.OK
    return payload


def _settings(server: str, dataset: str, settings: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return _post(
        server + "/report",
        json.dumps({"dataset_id": dataset, "settings": settings}).encode("utf-8"),
        "application/json",
    )


def test_page_is_served(server: str) -> None:
    with urlopen(server + "/", timeout=20) as response:
        page = response.read().decode("utf-8")
    assert response.status == HTTPStatus.OK
    assert "Анализатор вакансий" in page
    assert "fetch('/report'" in page


def test_analyze_endpoint_returns_options(server: str) -> None:
    payload = _upload(server, "example.csv", EXAMPLE.read_bytes())
    assert payload["ok"] is True
    assert payload["dataset_id"]
    assert [value for value, _ in payload["options"]["group_by"]] == ["city", "company", "currency"]
    assert [value for value, _ in payload["options"]["metric"]] == [
        "count", "median", "mean", "min", "max",
    ]
    assert payload["report"]["matched"] == 5


def test_report_endpoint_recomputes(server: str) -> None:
    dataset = _upload(server, "example.csv", EXAMPLE.read_bytes())["dataset_id"]

    status, payload = _settings(server, dataset, {
        "group_by": "currency", "metric": "mean", "top": 2,
        "filters": {"skill": "SQL"},
    })

    assert status == HTTPStatus.OK
    assert payload["report"]["matched"] == 4
    assert payload["report"]["groups"] == [{"key": "RUB", "vacancies": 4, "value": 180000.0}]
    assert payload["report"]["top_skills"] == [["python", 4], ["sql", 4]]


def test_report_endpoint_rejects_unknown_dataset(server: str) -> None:
    status, payload = _settings(server, "missing", {})
    assert status == HTTPStatus.NOT_FOUND
    assert payload["ok"] is False
    assert "заново" in payload["error"]


def test_report_endpoint_rejects_bad_settings(server: str) -> None:
    dataset = _upload(server, "example.csv", EXAMPLE.read_bytes())["dataset_id"]
    status, payload = _settings(server, dataset, {"metric": "sum"})
    assert status == HTTPStatus.BAD_REQUEST
    assert "показатель" in payload["error"]


def test_analyze_endpoint_reports_input_error(server: str) -> None:
    content_type, body = _multipart("bad.csv", b"id,notes\n1,text\n")
    status, payload = _post(server + "/analyze", body, content_type)
    assert status == HTTPStatus.BAD_REQUEST
    assert payload["ok"] is False
    assert "title" in payload["error"]


def _raw(server: str, request: bytes) -> str:
    host_port = server.split("//", 1)[1]
    host, port = host_port.split(":")
    with socket.create_connection((host, int(port)), timeout=10) as connection:
        connection.sendall(request)
        chunks = []
        while True:
            data = connection.recv(65536)
            if not data:
                break
            chunks.append(data)
    return b"".join(chunks).decode("utf-8", "replace")


@pytest.mark.parametrize("length", ["abc", "1.5", " 10x"])
def test_bad_content_length_returns_json(server: str, length: str) -> None:
    host_port = server.split("//", 1)[1]
    response = _raw(
        server,
        f"POST /report HTTP/1.1\r\nHost: {host_port}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {length}\r\nConnection: close\r\n\r\n".encode(),
    )
    assert "400 Bad Request" in response
    assert '"ok": false' in response


def test_foreign_host_is_rejected(server: str) -> None:
    content_type, body = _multipart("ok.csv", b"title,city\nDev,Kazan\n")
    response = _raw(
        server,
        b"POST /analyze HTTP/1.1\r\nHost: evil.example\r\n"
        + f"Content-Type: {content_type}\r\nContent-Length: {len(body)}\r\n"
        .encode() + b"Connection: close\r\n\r\n" + body,
    )
    assert "403 Forbidden" in response


def test_foreign_origin_is_rejected(server: str) -> None:
    content_type, body = _multipart("ok.csv", b"title,city\nDev,Kazan\n")
    request = Request(
        server + "/analyze", data=body, method="POST",
        headers={"Content-Type": content_type, "Origin": "http://evil.example"},
    )
    with pytest.raises(HTTPError) as caught:
        urlopen(request, timeout=20)
    assert caught.value.code == HTTPStatus.FORBIDDEN


def test_same_origin_is_allowed(server: str) -> None:
    content_type, body = _multipart("ok.csv", b"title,city\nDev,Kazan\n")
    request = Request(
        server + "/analyze", data=body, method="POST",
        headers={"Content-Type": content_type, "Origin": server},
    )
    with urlopen(request, timeout=20) as response:
        assert response.status == HTTPStatus.OK


def test_analyze_accepts_xlsx(server: str) -> None:
    import io

    import pandas as pd

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame({"title": ["Dev"], "city": ["Kazan"]}).to_excel(
            writer, sheet_name="Вакансии", index=False,
        )
    payload = _upload(server, "вакансии.xlsx", buffer.getvalue())
    assert payload["report"]["matched"] == 1
    assert payload["report"]["groups"][0]["key"] == "Kazan"


def test_analyze_accepts_non_ascii_filename(server: str) -> None:
    payload = _upload(server, "мои вакансии.csv", "title,city\nDev,Казань\n".encode("utf-8"))
    assert payload["report"]["accepted"] == 1


def test_analyze_rejects_too_large_length(server: str) -> None:
    response = _raw(
        server,
        b"POST /analyze HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        b"Content-Type: multipart/form-data; boundary=b\r\n"
        b"Content-Length: 25000000\r\nConnection: close\r\n\r\n",
    )
    assert "413" in response


def test_old_dataset_is_evicted(server: str) -> None:
    first = _upload(server, "one.csv", b"title,city\nDev,Kazan\n")["dataset_id"]
    for index in range(8):
        _upload(server, f"{index}.csv", b"title,city\nDev,Kazan\n")

    status, payload = _settings(server, first, {})
    assert status == HTTPStatus.NOT_FOUND
    assert payload["ok"] is False


def test_salary_range_is_validated(server: str) -> None:
    dataset = _upload(server, "ok.csv", b"title,city\nDev,Kazan\n")["dataset_id"]
    status, payload = _settings(
        server, dataset, {"filters": {"salary_min": 200000, "salary_max": 100000}},
    )
    assert status == HTTPStatus.BAD_REQUEST
    assert "не может быть больше" in payload["error"]
