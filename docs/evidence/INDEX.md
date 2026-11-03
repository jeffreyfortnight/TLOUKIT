# Что чем доказано

Индекс сырья. Открывай нужную строку, когда в главе встретилось число и хочется
проверить, откуда оно. Все прогоны делались на реальных файлах игры.

## Главные прогоны

| Файл | Что доказывает | Ключевые числа |
|---|---|---|
| `audit_presets_full_v3.jsonl` | полный прогон **всех** пресетов через реальный путь экспорта | 1208 пресетов: 1206 Success, 2 Partial, 0 Failed; 7246 PAK запрошено, 7243 дали GLB |
| `audit_presets_full_v3_SUMMARY.md` | разбор трёх «минусов» этого прогона | два PAK без геометрии + один дубликат в таблице игры — потерь нет |
| `audit_skeletons_full.jsonl` | все скелеты игры: имя, архив, sha256, число костей | 893 у Joel, 1074 у Ellie и т.д. |
| `texture_sources_actor97_2026-11-01.jsonl` | нативное разрешение каждой текстуры по ключу | 10165 уникальных ключей, все `master` |
| `texture_sources_actor97_2026-11-01.summary.json` | сводка по предыдущему: гистограмма gain | 8121 ключ с gain 16, 1637 с gain 8 |
| `_survey_actor97.json.gz` | срез «материал × группа» по actor97 | 21006 строк |
| `verified_material_graph.csv` | проверенный граф материалов и слотов | 5.6 МБ |

## Визуальные доказательства

| Файл | Что показывает |
|---|---|
| `lineup4_2026-10-31.blend` | сцена-линейка: все персонажи рядом, для сверки пропорций |
| `lineup_pre_joel_white_2026-11-01.png` | до фикса: Joel с белыми материалами |
| `lineup_post_fixes_2026-11-01.png` | после фикса |
| `lineup_post_joel_solo_2026-11-01.png` | Joel отдельно, контроль |
| `lineup5_2026-11-01/` + `.json` | пятый прогон линейки и его манифест |

## Внешние исследования

| Файл | Что это |
|---|---|
| `material_params_2026-10-27/` | отчёты внешнего ИИ по параметрам материала (CSV/JSON замеров) |
| `deep_research_output.md` | сводка внешнего исследования |

## Ранняя верификация формата (10.10.2026)

Первый слой доказательств, когда только разбирался PAK:
`local_decode_checks.json`, `payload_decode_checks.json`, `png_checks.json`,
`row_pitch_checks.json`, `provided_hash_checks.json`,
`provided_png_comparison.json`, `provided_png_differences_explained.json`,
`research_summary.json`, `research_detail_summary.json`, `source_module_map.json`.

Читать их сегодня нужно редко: выводы уже перенесены в `KNOWLEDGE_BASE.md`.
Логи (`baseline_tests.log`, `build.log`, `tests.log`) — снимки состояния на 10.10,
историческая ценность, не более.

## Мелкие прогоны по темам

`audit_ambiguity_fix`, `audit_bloater_kit`, `audit_clicker_kitv2`,
`audit_ellies_cloth`, `audit_kitindex_v2`, `audit_mil_debug`,
`audit_militia_crowdrig`, `audit_presets_diverse`, `audit_presets_ellies`,
`audit_presets_lineup`, `audit_presets_lineup4`, `audit_presets_round3`,
`audit_presets_sample`, `audit_ratking`, `audit_ratking_fix`, `audit_ratking_fix2`,
`audit_resolution_chain`, `audit_santa_compare`, `audit_presets_full`,
`audit_presets_full_2026-10-31`, `audit_presets_full_v2` — точечные проверки
конкретных багов. Каждый назван по теме; открывать только если глава ссылается
на этот баг.
