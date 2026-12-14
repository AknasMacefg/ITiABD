# Лабораторная работа № 4: Wikipedia, Wikidata и ответственный сбор данных через API

Проект обогащает данные о шести городах из предыдущих лабораторных работ
сведениями Wikipedia и Wikidata, объединяет их с витриной организаций
лабораторной III и сохраняет журналы запросов и ошибок. Последовательность
выполнения описана в `lab_4.ipynb`.

## Требования и проверенные версии

Требуется Python 3.10 или новее. Проект проверен на Python 3.13.2 и следующих
версиях пакетов из `requirements.txt`:

- `requests` 2.32.5
- `pandas` 2.3.2
- `matplotlib` 3.10.0
- `wikipedia-api` 0.16.0 (импортируется как `wikipediaapi`)
- `pywikibot` 11.7.0
- `jupyter` 1.1.1

Установите зависимости и откройте notebook из этой папки:

```powershell
python -m pip install -r requirements.txt
python -m jupyter lab lab_4.ipynb
```

Выполняйте этапы по порядку в `lab_4.ipynb`. Notebook вызывает функции
специализированных модулей: `wikipedia_client.py` (A–B),
`wikidata_client.py` (C), `http_client.py` (D–E) и `enrich_mart.py` (F).

Для этапов D и E нужен локальный учебный сервер. Перед выполнением соответствующих
ячеек запустите его в отдельном терминале, а после завершения лабораторной
остановите:

```powershell
python src/network_lab.py
```

Сервер привязан только к `127.0.0.1`: API работает на порту 8766, учебный proxy —
на порту 8877. Proxy пересылает запросы только локальному учебному серверу; это
не открытый proxy, его нельзя использовать для обхода ограничений доступа.

## User-Agent, правила доступа и повторные запросы

Клиенты представляются как `ITiABD-Lab4/1.0` и указывают общедоступную страницу
проекта. Не маскируйте автоматический клиент под браузер и не используйте чужие
контактные данные. Запросы к Wikimedia выполняются только для чтения. Соблюдайте
лимиты и правила сервиса, учитывайте `Retry-After`, а при ограничении доступа
снизьте нагрузку или прекратите запросы. Не меняйте IP-адреса и proxy, чтобы
обойти отказ.

Клиент Requests выдерживает интервал не менее одной секунды между новыми
запросами к Wikimedia Action API, кэширует успешные ответы на одинаковые
запросы на 24 часа и записывает фактические интервалы между несколькими сетевыми
запросами. Этап E обращается только к локальному серверу. Для HTTP 429 учитывается
`Retry-After` в секундах или в формате HTTP-даты. Для ответов 429, 500 и 503, а
также при включённой обработке timeout, выполняется не более трёх попыток;
если корректный срок повтора не указан, применяется ограниченная экспоненциальная
задержка. Ответы 400, 403 и 404 не повторяются. Pywikibot использует собственную
задержку между запросами; `wikipediaapi` также имеет ограниченный механизм
повторов, а между запросами сведений о странице и её краткого описания добавлена
пауза.

Кэш Wikipedia хранится в `data/cache/` и считается актуальным в течение 24 часов.
Чтобы обновить его, вызовите в notebook
`wikipedia_client.build_stage_b(force_refresh=True)` — только если обновление
действительно необходимо. Не повторяйте запросы без необходимости, когда можно
использовать сохранённые результаты.

## Структура проекта

```text
lab_4/
├── README.md
├── requirements.txt
├── lab_4.ipynb
├── src/
│   ├── wikipedia_client.py         # SQLite, Wikipedia API и кэш страниц
│   ├── wikidata_client.py          # Pywikibot, QID и свойства Wikidata
│   ├── http_client.py              # Requests, задержки, повторы, кэш, журнал и этапы D–E
│   ├── enrich_mart.py              # объединение витрины, контроль качества и графики
│   └── network_lab.py              # локальный HTTP-сервер и учебный proxy
├── data/
│   ├── raw/
│   │   ├── cities_source.csv
│   │   ├── wikipedia_pages.json
│   │   └── wikidata_entities.json
│   ├── cache/                      # создаётся автоматически при необходимости
│   └── processed/
│       ├── cities_enriched.csv
│       └── data_mart_final.csv
└── results/
    ├── api_errors.csv
    ├── network_log.csv
    ├── quality_report.csv
    ├── data_lineage.md
    ├── cities_chart.png
    ├── metadata_coverage.png
    └── report.md
```

## Результаты

- `data/raw/cities_source.csv`: `city_id`, `city_name`, `region_name`, извлечённые
  из SQLite.
- `data/raw/wikipedia_pages.json` и `data/raw/wikidata_entities.json`: сведения о
  статьях и сущностях, а также аудит утверждений о населении.
- `data/processed/cities_enriched.csv`: одна запись на каждый выбранный город.
- `data/processed/data_mart_final.csv`: строки витрины организаций лабораторной
  III с географическими сведениями; объединение выполняется по нормализованным
  названию города **и** региона.
- `data/processed/city_wikidata_mapping.csv`: явная таблица соответствий
  город/регион/ID/QID.
- `results/api_errors.csv`, `results/network_log.csv` и, если выполнялись
  сетевые запросы к Wikimedia, `results/request_intervals.csv`.
- `results/quality_report.csv` и `results/data_quality_report.json`.
- `results/data_lineage.md`, `results/report.md`, `results/cities_chart.png` и
  `results/metadata_coverage.png`.
- `results/wikidata_q649_control.json`, `results/local_header_checks.json`,
  `results/stage_e_experiments.json` и `results/stage_e_decisions.csv`.

## Данные и лицензии

Финансовые данные и сведения об организациях — локальная учебная витрина.
Краткие описания Wikipedia в обогащённой таблице ограничены 300 символами;
указывайте ссылку на статью, авторство и соблюдайте условия лицензии CC BY-SA.
Структурированные данные Wikidata распространяются по лицензии CC0. Для
населения выбирается самое позднее датированное утверждение `P1082` с
квалификатором `P585`, не имеющее deprecated rank. Недатированные значения не
представляются как актуальная численность. Подробное правило выбора и результаты
экспериментов приведены в `results/report.md`.
