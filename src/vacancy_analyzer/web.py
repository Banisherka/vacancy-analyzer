"""Локальный веб-интерфейс с настраиваемой статистикой."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import threading
import traceback
import webbrowser
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from email.parser import BytesParser
from email.policy import default as email_policy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import isfinite
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd

from .cleaning import iter_cleaned_rows
from .exceptions import VacancyInputError
from .reader import read_vacancies
from .report import (
    GROUP_BY_CHOICES, GROUP_LABELS, GROUP_PLURALS, METRIC_CHOICES, METRIC_LABELS,
    SORT_CHOICES, SORT_LABELS,
    Filters, Report, ReportSettings, build_report,
)

_MAX_BODY = 20 * 1024 * 1024
_MAX_DATASETS = 8
_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]+)?")

_DATASETS: OrderedDict[str, pd.DataFrame] = OrderedDict()
_DATASETS_LOCK = threading.Lock()

_PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Анализатор вакансий</title>
<style>
  :root {
    --ink: #17202b; --muted: #5b6779; --line: #dfe4ec; --accent: #157f6d;
    --accent-soft: #e3f2ee; --danger: #b3261e;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 36px 20px 64px; background: #f4f6f9; color: var(--ink);
    font: 16px/1.55 "Segoe UI", system-ui, -apple-system, sans-serif;
  }
  main { max-width: 940px; margin: 0 auto; }
  header { margin-bottom: 20px; }
  h1 { margin: 0 0 6px; font-size: 30px; letter-spacing: -.02em; }
  .lede { margin: 0; color: var(--muted); }
  .card {
    background: #fff; border: 1px solid var(--line); border-radius: 14px;
    padding: 16px 18px; box-shadow: 0 1px 2px rgba(23, 32, 43, .04);
    margin-bottom: 16px;
  }
  .drop {
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 6px; min-height: 120px; padding: 20px; cursor: pointer; text-align: center;
    border: 1.5px dashed #b9c3d2; border-radius: 11px; background: #fbfcfe;
    transition: border-color .15s, background .15s;
  }
  .drop:hover, .drop.over { border-color: var(--accent); background: var(--accent-soft); }
  .drop-title { font-weight: 600; }
  .drop-hint { color: var(--muted); font-size: 14px; }
  .status { margin: 10px 2px 0; min-height: 20px; font-size: 14px; color: var(--muted); }
  .status.error { color: var(--danger); }
  .status.ok { color: var(--accent); }
  .row { display: flex; flex-wrap: wrap; gap: 12px 14px; align-items: flex-end; }
  .row + .row { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
  label.field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--muted); }
  select, input {
    font: inherit; font-size: 15px; color: var(--ink); padding: 7px 9px;
    border: 1px solid #c8d1de; border-radius: 8px; background: #fff; min-width: 132px;
  }
  input[type=number] { min-width: 116px; }
  select:focus, input:focus { outline: 2px solid var(--accent-soft); border-color: var(--accent); }
  button {
    font: inherit; font-size: 14px; padding: 8px 14px; cursor: pointer;
    border: 1px solid #c8d1de; border-radius: 8px; background: #fff; color: var(--ink);
  }
  button:hover { border-color: var(--accent); color: var(--accent); }
  .summary {
    display: grid; gap: 12px; margin-bottom: 20px;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  }
  .metric { background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
  .metric span { display: block; font-size: 13px; color: var(--muted); }
  .metric strong { font-size: 25px; font-weight: 600; letter-spacing: -.02em; }
  h2 { margin: 24px 0 10px; font-size: 18px; }
  h2 small { font-weight: 400; font-size: 13px; color: var(--muted); margin-left: 6px; }
  table { width: 100%; border-collapse: collapse; background: #fff; }
  th, td { padding: 9px 12px; border-bottom: 1px solid var(--line); text-align: left; }
  th { font-size: 13px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  tbody tr:last-child td { border-bottom: none; }
  .skills { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
  .skills li { display: grid; grid-template-columns: 170px 1fr 44px; align-items: center; gap: 12px; }
  .skills .name { overflow-wrap: anywhere; }
  .track { display: block; height: 8px; border-radius: 4px; background: #edf0f5; overflow: hidden; }
  .fill { display: block; height: 100%; border-radius: 4px; background: var(--accent); }
  .skills .count { text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
  .notes { margin: 0; padding-left: 20px; color: var(--muted); }
  .notes b { color: var(--ink); font-weight: 600; }
  .empty { color: var(--muted); margin: 0; }
  footer { margin-top: 26px; font-size: 13px; color: var(--muted); }
</style>
</head>
<body>
<main>
  <header>
    <h1>Анализатор вакансий</h1>
    <p class="lede">Загрузите CSV или XLSX, выберите разрез, показатель и фильтры.</p>
  </header>

  <section class="card">
    <label class="drop" id="drop" for="file">
      <input id="file" type="file" accept=".csv,.xlsx" hidden>
      <span class="drop-title">Перетащите файл сюда</span>
      <span class="drop-hint">или нажмите, чтобы выбрать CSV или XLSX до 20 МБ</span>
    </label>
    <p class="status" id="status" role="status"></p>
  </section>

  <section class="card" id="controls" hidden>
    <div class="row">
      <label class="field">Разрез
        <select id="groupBy"></select>
      </label>
      <label class="field">Показатель
        <select id="metric"></select>
      </label>
      <label class="field">Сортировка
        <select id="sort"></select>
      </label>
      <label class="field">Навыков в топе
        <input id="top" type="number" min="1" max="50" step="1" value="10">
      </label>
      <label class="field">Строк группировки
        <input id="limit" type="number" min="1" max="100" step="1" value="20">
      </label>
    </div>
    <div class="row">
      <label class="field">Город
        <input id="fCity" placeholder="любой">
      </label>
      <label class="field">Компания
        <input id="fCompany" placeholder="любая">
      </label>
      <label class="field">Навык
        <input id="fSkill" placeholder="любой">
      </label>
      <label class="field">Зарплата от
        <input id="fMin" type="number" min="0" step="1000" placeholder="без ограничения">
      </label>
      <label class="field">Зарплата до
        <input id="fMax" type="number" min="0" step="1000" placeholder="без ограничения">
      </label>
      <button id="reset" type="button">Сбросить</button>
    </div>
  </section>

  <section id="result" hidden>
    <div class="summary" id="summary"></div>
    <h2 id="groupsTitle">Города</h2>
    <table>
      <thead id="groupsHead"></thead>
      <tbody id="groupsBody"></tbody>
    </table>
    <h2>Навыки</h2>
    <ul class="skills" id="skills"></ul>
    <h2>Пропуски и зарплаты</h2>
    <ul class="notes" id="notes"></ul>
  </section>

  <footer>Файл обрабатывается на этом компьютере и никуда не отправляется.</footer>
</main>
<script>
  const drop = document.getElementById('drop');
  const input = document.getElementById('file');
  const status = document.getElementById('status');
  const result = document.getElementById('result');
  const controls = document.getElementById('controls');
  const fields = {
    groupBy: document.getElementById('groupBy'),
    metric: document.getElementById('metric'),
    sort: document.getElementById('sort'),
    top: document.getElementById('top'),
    limit: document.getElementById('limit'),
    city: document.getElementById('fCity'),
    company: document.getElementById('fCompany'),
    skill: document.getElementById('fSkill'),
    min: document.getElementById('fMin'),
    max: document.getElementById('fMax'),
  };

  let datasetId = null;
  let options = { group_by: [], metric: [], sort: [] };
  let timer = null;
  let requestId = 0;

  function setStatus(text, kind) {
    status.textContent = text;
    status.className = 'status' + (kind ? ' ' + kind : '');
  }

  ['dragenter', 'dragover'].forEach(name => drop.addEventListener(name, event => {
    event.preventDefault();
    drop.classList.add('over');
  }));
  ['dragleave', 'drop'].forEach(name => drop.addEventListener(name, event => {
    event.preventDefault();
    drop.classList.remove('over');
  }));
  drop.addEventListener('drop', event => {
    const files = event.dataTransfer.files;
    if (files.length) upload(files[0]);
  });
  input.addEventListener('change', () => {
    if (input.files.length) upload(input.files[0]);
  });

  function fillSelect(select, pairs) {
    select.replaceChildren(...pairs.map(([value, label]) => {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      return option;
    }));
  }

  function currentSettings() {
    const number = (field, fallback) =>
      field.value.trim() === '' ? fallback : Number(field.value);
    return {
      group_by: fields.groupBy.value,
      metric: fields.metric.value,
      sort: fields.sort.value,
      top: number(fields.top, 10),
      limit: number(fields.limit, 20),
      filters: {
        city: fields.city.value.trim(),
        company: fields.company.value.trim(),
        skill: fields.skill.value.trim(),
        salary_min: fields.min.value === '' ? null : Number(fields.min.value),
        salary_max: fields.max.value === '' ? null : Number(fields.max.value),
      },
    };
  }

  function resetControls() {
    fields.groupBy.value = 'city';
    fields.metric.value = 'median';
    fields.sort.value = 'count';
    fields.top.value = '10';
    fields.limit.value = '20';
    fields.city.value = '';
    fields.company.value = '';
    fields.skill.value = '';
    fields.min.value = '';
    fields.max.value = '';
  }

  async function upload(file) {
    result.hidden = true;
    controls.hidden = true;
    requestId += 1;  // отменяем применение ответов на старые пересчёты
    if (file.size > 20 * 1024 * 1024) {
      setStatus('Файл больше 20 МБ. Уменьшите выгрузку и попробуйте снова.', 'error');
      return;
    }
    setStatus('Обрабатываю ' + file.name, 'busy');
    const body = new FormData();
    body.append('file', file);
    try {
      const response = await fetch('/analyze', { method: 'POST', body });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setStatus(payload.error || 'Не удалось разобрать файл.', 'error');
        return;
      }
      datasetId = payload.dataset_id;
      options = payload.options;
      fillSelect(fields.groupBy, options.group_by);
      fillSelect(fields.metric, options.metric);
      fillSelect(fields.sort, options.sort);
      resetControls();
      controls.hidden = false;
      setStatus('Готово. ' + file.name, 'ok');
      render(payload.report);
    } catch (error) {
      setStatus('Сервер недоступен. Запустите его заново.', 'error');
    }
  }

  async function refresh() {
    if (!datasetId) return;
    const ticket = ++requestId;
    try {
      const response = await fetch('/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dataset_id: datasetId, settings: currentSettings() }),
      });
      const payload = await response.json();
      if (ticket !== requestId) return;  // пришёл ответ на устаревший запрос
      if (!response.ok || !payload.ok) {
        setStatus(payload.error || 'Не удалось пересчитать отчёт.', 'error');
        return;
      }
      setStatus('Пересчитано.', 'ok');
      render(payload.report);
    } catch (error) {
      if (ticket === requestId) setStatus('Сервер недоступен. Запустите его заново.', 'error');
    }
  }

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 250);
  }

  Object.values(fields).forEach(field => {
    field.addEventListener('input', schedule);
    field.addEventListener('change', schedule);
  });

  document.getElementById('reset').addEventListener('click', () => {
    resetControls();
    refresh();
  });

  function cell(text, numeric) {
    const td = document.createElement('td');
    td.textContent = text;
    if (numeric) td.className = 'num';
    return td;
  }

  function heading(text, numeric) {
    const th = document.createElement('th');
    th.textContent = text;
    if (numeric) th.className = 'num';
    return th;
  }

  function money(value) {
    return new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(value) + ' ₽';
  }

  function render(report) {
    const summary = document.getElementById('summary');
    summary.replaceChildren(...[
      ['Строк прочитано', report.total],
      ['Вакансий принято', report.accepted],
      ['После фильтров', report.matched],
      ['Пропущено', report.rejected_total],
    ].map(([label, value]) => {
      const box = document.createElement('div');
      box.className = 'metric';
      const caption = document.createElement('span');
      caption.textContent = label;
      const number = document.createElement('strong');
      number.textContent = String(value);
      box.append(caption, number);
      return box;
    }));

    const title = document.getElementById('groupsTitle');
    const shown = report.group_total > report.groups.length
      ? ' · показаны ' + report.groups.length + ' из ' + report.group_total
      : '';
    title.textContent = report.group_plural;
    const note = document.createElement('small');
    note.textContent = report.metric_label + shown;
    title.append(note);

    const head = document.getElementById('groupsHead');
    const headRow = document.createElement('tr');
    headRow.append(heading(report.group_label, false), heading('Вакансий', true));
    if (report.metric !== 'count') headRow.append(heading(report.metric_label, true));
    head.replaceChildren(headRow);

    const body = document.getElementById('groupsBody');
    if (!report.groups.length) {
      const row = document.createElement('tr');
      const empty = cell('Нет вакансий под заданные условия.', false);
      empty.colSpan = report.metric === 'count' ? 2 : 3;
      row.append(empty);
      body.replaceChildren(row);
    } else {
      body.replaceChildren(...report.groups.map(group => {
        const row = document.createElement('tr');
        row.append(cell(group.key, false), cell(String(group.vacancies), true));
        if (report.metric !== 'count') {
          row.append(cell(group.value === null ? 'нет данных' : money(group.value), true));
        }
        return row;
      }));
    }

    const skills = document.getElementById('skills');
    const best = report.top_skills.length ? report.top_skills[0][1] : 1;
    if (!report.top_skills.length) {
      const item = document.createElement('li');
      item.className = 'empty';
      item.textContent = 'Нет данных.';
      skills.replaceChildren(item);
    } else {
      skills.replaceChildren(...report.top_skills.map(([name, count]) => {
        const item = document.createElement('li');
        const label = document.createElement('span');
        label.className = 'name';
        label.textContent = name;
        const track = document.createElement('span');
        track.className = 'track';
        const fill = document.createElement('span');
        fill.className = 'fill';
        fill.style.width = Math.max(4, Math.round(count / best * 100)) + '%';
        track.append(fill);
        const number = document.createElement('span');
        number.className = 'count';
        number.textContent = String(count);
        item.append(label, track, number);
        return item;
      }));
    }

    const notes = document.getElementById('notes');
    const lines = [
      ['Нет названия', report.rejected.missing_title],
      ['Нет города', report.rejected.missing_city],
      ['Дубли', report.rejected.duplicate],
      ['Зарплата не указана', report.salary_issues.missing_salary],
      ['Зарплата некорректна', report.salary_issues.invalid_salary],
      ['Валюта не RUB или не указана', report.salary_issues.non_rub_salary],
    ];
    notes.replaceChildren(...lines.map(([name, value]) => {
      const item = document.createElement('li');
      const bold = document.createElement('b');
      bold.textContent = name + ': ';
      item.append(bold, document.createTextNode(String(value)));
      return item;
    }));

    result.hidden = false;
  }
</script>
</body>
</html>
"""


def report_to_dict(report: Report) -> dict[str, Any]:
    """Преобразовать отчёт в структуру для JSON."""
    settings = report.settings
    filters = settings.filters
    return {
        "total": report.total,
        "accepted": report.accepted,
        "matched": report.matched,
        "rejected": report.rejected,
        "rejected_total": sum(report.rejected.values()),
        "salary_issues": report.salary_issues,
        "salary_issue_total": sum(report.salary_issues.values()),
        "group_by": settings.group_by,
        "group_label": GROUP_LABELS[settings.group_by],
        "group_plural": GROUP_PLURALS[settings.group_by],
        "metric": settings.metric,
        "metric_label": METRIC_LABELS[settings.metric],
        "sort": settings.sort,
        "sort_label": SORT_LABELS[settings.sort],
        "group_total": report.group_total,
        "groups": [
            {"key": row.key, "vacancies": row.vacancies, "value": row.value}
            for row in report.groups
        ],
        "top_skills": [[skill, count] for skill, count in report.top_skills],
        "filters": {
            "city": filters.city,
            "company": filters.company,
            "skill": filters.skill,
            "salary_min": filters.salary_min,
            "salary_max": filters.salary_max,
        },
    }


def options_dict() -> dict[str, list[list[str]]]:
    """Подписи для выпадающих списков интерфейса."""
    return {
        "group_by": [[value, GROUP_LABELS[value]] for value in GROUP_BY_CHOICES],
        "metric": [[value, METRIC_LABELS[value]] for value in METRIC_CHOICES],
        "sort": [[value, SORT_LABELS[value]] for value in SORT_CHOICES],
    }


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_amount(value: Any, field: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"Поле «{field}» должно быть числом.")
    if isinstance(value, (int, float)):
        amount = float(value)
    elif isinstance(value, str):
        # Тот же формат, что и в файле: пробелы между тысячами допустимы.
        text = "".join(value.split()).replace("\u00a0", "")
        if not _AMOUNT.fullmatch(text):
            raise ValueError(f"Поле «{field}» должно быть числом, например 150000.")
        amount = float(text)
    else:
        raise ValueError(f"Поле «{field}» должно быть числом, например 150000.")
    if not isfinite(amount) or amount < 0:
        raise ValueError(f"Поле «{field}» не может быть отрицательным.")
    return amount


def _positive_int(value: Any, field: str, default: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError(f"Поле «{field}» должно быть целым числом.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        number = int(value.strip())
    else:
        raise ValueError(f"Поле «{field}» должно быть целым числом.")
    if number < 1 or number > 100:
        raise ValueError(f"Поле «{field}» должно быть от 1 до 100.")
    return number


def parse_settings(payload: Any) -> ReportSettings:
    """Проверить настройки, пришедшие из интерфейса."""
    if not isinstance(payload, Mapping):
        raise ValueError("Настройки должны быть объектом.")
    raw_filters = payload.get("filters") or {}
    if not isinstance(raw_filters, Mapping):
        raise ValueError("Фильтры должны быть объектом.")
    group_by = str(payload.get("group_by", "city"))
    metric = str(payload.get("metric", "median"))
    sort = str(payload.get("sort", "count"))
    try:
        return ReportSettings(
            group_by=group_by,  # type: ignore[arg-type]
            metric=metric,  # type: ignore[arg-type]
            sort=sort,  # type: ignore[arg-type]
            top=_positive_int(payload.get("top"), "top", 10),
            limit=_positive_int(payload.get("limit"), "limit", 20),
            filters=Filters(
                city=_optional_text(raw_filters.get("city")),
                company=_optional_text(raw_filters.get("company")),
                skill=_optional_text(raw_filters.get("skill")),
                salary_min=_optional_amount(raw_filters.get("salary_min"), "salary_min"),
                salary_max=_optional_amount(raw_filters.get("salary_max"), "salary_max"),
            ),
        )
    except ValueError as error:
        raise ValueError(str(error)) from error


def load_dataset(name: str, data: bytes) -> pd.DataFrame:
    """Сохранить загруженный файл во временную папку и прочитать его."""
    if not data:
        raise VacancyInputError(f"«{name}»: файл пуст.")
    suffix = Path(name).suffix.lower()
    # Временная папка удаляется вместе с копией файла даже при ошибке разбора.
    with tempfile.TemporaryDirectory(prefix="vacancy-analyzer-") as directory:
        path = Path(directory) / f"upload{suffix}"
        path.write_bytes(data)
        return read_vacancies(path, display_name=name)


def analyze_table(table: pd.DataFrame, settings: ReportSettings | None = None) -> dict[str, Any]:
    """Посчитать отчёт по уже загруженной таблице."""
    return report_to_dict(build_report(iter_cleaned_rows(table), settings))


def analyze_file(
    name: str, data: bytes, settings: ReportSettings | None = None,
) -> dict[str, Any]:
    """Прочитать загруженный файл и вернуть отчёт."""
    return analyze_table(load_dataset(name, data), settings)


def _store(table: pd.DataFrame) -> str:
    token = uuid4().hex
    with _DATASETS_LOCK:
        _DATASETS[token] = table
        while len(_DATASETS) > _MAX_DATASETS:
            _DATASETS.popitem(last=False)
    return token


def _load(token: str) -> pd.DataFrame | None:
    with _DATASETS_LOCK:
        table = _DATASETS.get(token)
        if table is not None:
            _DATASETS.move_to_end(token)
        return table


def parse_upload(content_type: str, body: bytes) -> tuple[str, bytes]:
    """Достать имя и содержимое файла из тела multipart-запроса."""
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("Ожидался файл, отправленный формой.")
    if "boundary=" not in content_type:
        raise ValueError("В запросе нет границы multipart.")
    boundary = content_type.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"')
    if f"--{boundary}--".encode("utf-8") not in body:
        raise ValueError("Файл загружен не полностью. Попробуйте ещё раз.")
    message = BytesParser(policy=email_policy).parsebytes(
        b"Content-Type: " + content_type.encode("utf-8") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    for part in message.iter_parts():
        if part.get_param("name", header="content-disposition") == "file":
            filename = part.get_filename() or ""
            payload = part.get_payload(decode=True) or b""
            if not filename:
                raise ValueError("В запросе нет имени файла.")
            if not payload:
                raise ValueError(f"«{filename}»: файл пуст.")
            if not isinstance(payload, bytes):
                raise ValueError("Не удалось прочитать содержимое файла.")
            return filename, payload
    raise ValueError("В запросе нет файла.")


class Handler(BaseHTTPRequestHandler):
    """Отдаёт страницу, принимает файл и пересчитывает отчёт."""

    server_version = "VacancyAnalyzer/0.2"
    # Клиент, который замолчал посреди тела запроса, не должен держать поток вечно.
    timeout = 30

    def do_GET(self) -> None:
        if self.path in {"/", "/index.html"}:
            self._send(HTTPStatus.OK, _PAGE.encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        try:
            if not self._origin_allowed():
                self._json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Запрос с чужой страницы отклонён."})
                return
            if self.path == "/analyze":
                self._analyze()
            elif self.path == "/report":
                self._report()
            else:
                self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:  # noqa: BLE001 - сервер не должен падать от одного запроса
            traceback.print_exc()
            try:
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "ok": False,
                    "error": "Внутренняя ошибка сервера. Попробуйте другой файл.",
                })
            except OSError:
                self.close_connection = True

    def _origin_allowed(self) -> bool:
        """Не принимать POST с чужих сайтов и запросы с подменённым Host.

        Проверка Host закрывает DNS-rebinding: чужое имя не совпадёт с localhost.
        """
        host = self.headers.get("Host", "")
        hostname = host.rsplit(":", 1)[0].strip("[]").lower()
        if hostname not in {"127.0.0.1", "localhost", "::1"}:
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin in {f"http://{host}", f"https://{host}"}

    def _content_length(self, limit: int, too_large: str) -> int | None:
        raw = (self.headers.get("Content-Length") or "0").strip()
        if not raw.isascii() or not raw.isdecimal():
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Неверная длина запроса."})
            return None
        length = int(raw)
        if length > limit:
            # Вычитываем начало тела, чтобы браузер успел получить ответ, а не сброс.
            self.close_connection = True
            try:
                self._discard(length)
            except (TimeoutError, OSError):
                pass
            try:
                self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"ok": False, "error": too_large})
            except OSError:
                pass
            return None
        return length

    def _discard(self, length: int) -> None:
        """Прочитать и отбросить начало тела, не дольше секунды."""
        previous = self.connection.gettimeout()
        self.connection.settimeout(1.0)
        try:
            remaining = min(length, 4 * 1024 * 1024)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 64 * 1024))
                if not chunk:
                    return
                remaining -= len(chunk)
        finally:
            self.connection.settimeout(previous)

    def _analyze(self) -> None:
        length = self._content_length(_MAX_BODY, "Файл больше 20 МБ.")
        if length is None:
            return
        try:
            name, data = parse_upload(self.headers.get("Content-Type", ""), self.rfile.read(length))
            table = load_dataset(name, data)
        except (VacancyInputError, ValueError) as error:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error)})
            return
        except OSError as error:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"Ошибка чтения: {error}"})
            return
        # Сначала считаем отчёт, потом занимаем слот: иначе ошибка расчёта
        # оставляла бы датасет в памяти без выданного dataset_id.
        report = analyze_table(table)
        self._json(HTTPStatus.OK, {
            "ok": True,
            "dataset_id": _store(table),
            "options": options_dict(),
            "report": report,
        })

    def _report(self) -> None:
        length = self._content_length(64 * 1024, "Слишком большой запрос.")
        if length is None:
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Тело запроса не является корректным JSON."})
            return
        if not isinstance(payload, dict):
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Ожидался объект с настройками."})
            return
        table = _load(str(payload.get("dataset_id", "")))
        if table is None:
            self._json(HTTPStatus.NOT_FOUND, {
                "ok": False,
                "error": "Файл больше не хранится на сервере. Загрузите его заново.",
            })
            return
        try:
            settings = parse_settings(payload.get("settings") or {})
        except ValueError as error:
            self._json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error)})
            return
        self._json(HTTPStatus.OK, {"ok": True, "report": analyze_table(table, settings)})

    def _json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Не засорять консоль запросами браузера."""


def _port(text: str) -> int:
    if not (text.isascii() and text.isdecimal()):
        raise argparse.ArgumentTypeError("Укажите порт от 1 до 65535.")
    number = int(text)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("Укажите порт от 1 до 65535.")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Веб-интерфейс анализатора вакансий.")
    parser.add_argument("--port", type=_port, default=8000, help="порт на локальном компьютере")
    parser.add_argument("--no-browser", action="store_true", help="не открывать браузер автоматически")
    args = parser.parse_args(argv)

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as error:
        print(f"Не удалось занять порт {args.port}: {error}")
        print(f"Закройте другую копию программы или запустите с другим портом: --port {args.port + 1}")
        return 1
    port = int(server.server_address[1])
    url = f"http://127.0.0.1:{port}/"
    print(f"Анализатор вакансий: {url}")
    print("Для остановки нажмите Ctrl+C.")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
