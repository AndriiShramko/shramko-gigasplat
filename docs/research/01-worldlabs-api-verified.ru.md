---
type: research
status: done
tags: [gigasplat, world-labs, atlas, api]
created: 2026-12-20
summary: "World Labs Atlas API по первоисточникам на 2026-12-20: эндпоинты, лимиты (128 видов, 1280×720, ~2M сплатов на реконструкцию), цены, бесплатный уровень, ToS о нескольких аккаунтах, инструменты; Marble закрывается 2027-01-08."
---

# World Labs API — проверенная правда (агент разведки 1, 2026-12-20)

Машинная версия: `worldlabs_api_facts.json` рядом. Все цифры checked 2026-12-20. Главный источник: документация Atlas `https://docs.atlas.worldlabs.ai` (у любой страницы есть `.md`-версия, оглавление `/llms.txt`).

## Status
- [x] Q1 продукты и закрытие Marble
- [x] Q2 эндпоинты и схемы
- [x] Q3 что ограничивает детализацию
- [x] Q4 цены и бесплатный уровень (цены генерации видов официально не опубликованы)
- [x] Q5 ToS
- [x] Q6 официальные инструменты
- [x] Q7 проверка утверждений прошлого агента
- [x] JSON

## Q3 (главное): что ограничивает детализацию

| Cap | Value | Source | Conf. |
|---|---|---|---|
| Max resolution of a generated view | 1280×720 (also 720×1280, 960×720, 528×704); atlasChisel targets only 1280×720 | docs.atlas…/atlas-generate.md, depth-guided-generation.md | high |
| Model native context | 14B, 128 views at 1280×720, distilled to 8 steps | worldlabs.ai/blog/atlas-paper | high |
| Views per request (rollout budget, Chisel) | 128; target with depth or image = 4 views, camera-only target = 1, context photo = 1; over budget → accepted, then operation fails | depth-guided-generation.md | high |
| atlasGenerate targets per request | ~1,500 with 8 context frames; depth in the same call only if ≤11 context, ≤32 targets, not 720×1280 | atlas-generate.md | high |
| Frames per reconstruction | Refined 2–512, Draft 2–32 | posed-images-to-splats.md | high |
| Splats per reconstruction | 2,000,000 (doc example and real 8-frame run; skill names file `refinedSplats_2000000.spz`); no request field to choose a count; doc calls the number "illustrative" | scene-to-splats.md, worldlabsai/skills atlas-splats | medium |
| Focus of a reconstruction | `regionOfInterest`: 1–16 oriented boxes, half-extents in metres; "rest of the scene is still reconstructed" | api-reference/posed-images2-splats.md | high |
| Official expand / compose / chunks in Atlas | none as API; method is building the scene "in rounds of views" | skills README, build-a-scene.md | high |

Вывод для дизайна:
- **Детализация упирается в три вещи.** Каждый вид не больше 0,92 Мп, поэтому плотность пикселя на объекте даёт только близость камеры. Одна реконструкция в облаке даёт около 2M сплатов (фиксированный размер выдачи, не тариф). Согласованность держится только внутри одного запроса (до 128 «слотов»). 2M это потолок одного вызова `posedImages2Splats`, а не мира: 50M собирается только из многих вызовов или локальным обучением.
- **(a) Крупные планы существующего мира в произвольных позах: да.** `atlasGenerate` берёт posed RGBD-контекст (картинка + камера + глубина обязательны) и любые pinhole-камеры-цели. С `returnDepth` кадры приходят в системе координат и масштабе запроса. Контекст может быть любым posed RGBD, значит рендеры черновых сплатов или скана с глубиной из Blender подходят. Документация прямо не говорит «рендеры можно», это надо проверить первым тестом.
- **Ограничение:** отдельные запросы не делят сгенерированный контекст. Документация предупреждает, что сшивка отдельных пачек даёт скачки и мерцание, а тот же seed не делает пачки эквивалентными. Значит каждую пачку крупных планов надо якорить перекрывающимися уже принятыми видами (до 11 кадров контекста при глубине в том же вызове).
- **(b) Плотный локальный кусок в той же системе координат: да.** `posedImages2Splats` пишет SPZ «в том же мире, что и присланные камеры». `regionOfInterest` фокусирует реконструкцию на коробке. Какая доля из ~2M уходит в коробку, не сказано (проверить тестом). Слияние кусков, дедупликация перекрытий и LoD остаются на нас.
- Сервис внутри нормализует масштаб сцены (Chisel: 90-й перцентиль обратной глубины ≈ 1), но выдаёт результат в масштабе запроса. Метрический масштаб задают позиции камер; при чистом вращении глубина не восстанавливается.

## Q1: продукты, куда целиться

| Product | Status | URL |
|---|---|---|
| **Atlas** (Viewfinder, Chisel, Darkroom, Splat Lens, Frameboy + Developer API) | current; **target this** | atlas.worldlabs.ai, API `https://api.atlas.worldlabs.ai/api/v2` |
| Marble app + Marble/World API (`api.worldlabs.ai/marble/v1`) | shutting down | docs.worldlabs.ai |

Закрытие Marble **VERIFIED** (docs.worldlabs.ai/discontinuation.md). Новые аккаунты Marble уже не создаются. 2026-12-08 закончились покупки кредитов и автопополнение (и в приложении, и в API). 2027-01-08 Marble и `api.worldlabs.ai` выключаются. До 2027-02-28 файлы ещё лежат на `cdn.marble.worldlabs.ai`, потом удаляются. Неиспользованные кредиты возвращают после 8 января. Atlas это отдельный продукт со своими аккаунтами и ключами. Все сторонние обёртки под Marble API (worldlabs-mcp, Worldlabs-Comfy, Unity-клиенты) мертвы через 19 дней.

## Q2: API для Python-клиента

Общее:
- Заголовок `WLT-Api-Key`; ключ привязан к одному проекту (assets, operations, usage, бюджет по проекту).
- `Idempotency-Key` до 128 символов: повтор с тем же ключом и тем же телом возвращает ту же операцию и не списывает второй раз.
- Все задачи `POST /api/v2/tasks:<name>` асинхронные и возвращают Operation `{id, done, error, response, metadata, expiresAtSecs, createdAtSecs}`.
- Ожидание: `GET /operations/{id}`, `POST /operations/{id}:wait` или вебхук (https:443, подписанный, повторы 24 ч). `?wait=true` блокирует до неопубликованного потолка.
- Позы camera-to-world, кватернион XYZW, `coordinateSystem` = `rub` (OpenGL, по умолчанию) или `rdf` (OpenCV). Интринсики в пикселях, только pinhole без дисторсии.
- Ассет (`TaskAsset`) это одно из трёх: `assetId`, base64 меньше 10 MiB или публичный URL. Загрузка файлов до 1 GiB через upload URL (живёт 30 мин). Ссылка на результат живёт 24 ч, `assetId` до удаления.
- Глубина передаётся как линейный EXR в мировых единицах (`depthAsset`) или как лог-PNG с `zMin`/`zMax`. Кадры на выходе JPEG, глубина float32 EXR (half-float, если ответ пришёл сразу в запросе).

| Task | Key inputs / limits | Output |
|---|---|---|
| `images2PosedRGBD` | 1–64 images; `targetResolution` one of the 4 grids; `refinePoses` (bundle adjust, ≥2 frames, extra cost) | posed RGBD (camera + linear depth EXR + confidence) |
| `atlasTextToImage` | prompt; optional `returnDepth` | images (+ metric depth) |
| `atlasComposePrompt` | images → reusable `enhancedPrompt`; `maxCharacters`, `seed` | caption JSON |
| `atlasGenerate` | `contextFrames` ≥1 posed RGBD (same size), `targetCameras` ≥1 (one size), `prompt`, `enhancePrompt`=true, `returnDepth`, `modelParameters{seed=42, numSteps 1–100}` | `frames[]` in target order, `promptUsed` |
| `atlasChisel` | `targetFrames` 1–1440 (1280×720; optional image, mask, depth, depth mask; all-or-none per field), `prompt` required, `contextFrames` (RGB+camera, any res), `styleReferenceImageAsset`, `voxelSize` 0–0.4, `returnDepth` needs 2–256 targets | `frames[]` |
| `posedImages2Splats` | `posedFrames` 2–512 (draft 2–32), depth required, one grid; `refine` (in guide, **missing from JSON schema**); `regionOfInterest` 1–16 OBB | `refinedSplats{count: SPZ}` or `draftSplat` |
| `splats2Mesh` | `splatAsset` (.spz), `resolution` (power of 2), `textureMode`, `depthSource` render/stereo … | GLB |

- **Seeds:** по умолчанию 42. Документация говорит прямо: точное совпадение выдачи не гарантировано, даже при том же seed и тех же камерах.
- **Модель:** Atlas сам выбирает маршрут модели по числу контекста, целей и размеру, поля `model` нет. Смена числа целей может сменить маршрут.
- **Форматы:** сплаты отдаются только в SPZ (PLY из API Atlas нет, конвертировать у себя), меш в GLB.
- **Splat best practices:** открытые большие пространства, небо, листва и голые стены дают «пух»; одна комната требует 8–16 видов.

## Q4: цены и бесплатный уровень

| Item | Price | Source | Conf. |
|---|---|---|---|
| Credit rate (Atlas) | 1,000 credits = $1 | billing.md | high |
| posedImages2Splats Refined | 5,000 cr = $5 per successful run; failed runs free | posed-images-to-splats.md | high |
| posedImages2Splats Draft | 500 cr = $0.50 | same | high |
| atlasGenerate views | $0.04 first frame + $0.008 each next frame, 720p (= 40 + 8 cr) | DeepLearning.AI The Batch (press) | low-medium |
| Generation with depth, atlasChisel, images2PosedRGBD, splats2Mesh | **not published**; rate card only inside the signed-in platform, docs say not to hard-code | billing.md, vr.org | — |
| Studio: prompt enhance / Chisel caption / image edit / upscale / Frameboy | 20 / 20 / 125 / 10 / 500 cr | billing.md | high |
| Free credits | $10 API + separate $10 web apps at signup (= 10,000 API credits) | The Batch (press); docs mention one-time "signup credits" | low-medium |

- **Бесплатный уровень:** «10 000 кредитов на бесплатный аккаунт» по сумме совпадает с $10 API. Слово «ежемесячно» не подтверждается: в документации это разовые «signup credits».
- **Срок кредитов, противоречие:** billing.md говорит, что купленные кредиты не сгорают. ToS 4.7(c) (12.17.26) говорит, что API-кредиты действуют 1 год, если на Pricing Page не сказано иначе.
- **Лимиты расходов:** месячные в USD, на весь аккаунт и на проект. Задачи, уже запущенные к моменту лимита, доживают.
- **Скорость:** лимиты частоты и параллельности «To be announced». Счёт общий на веб-приложение, API и playground. Мутации ограничены 10 запросами в секунду. При отказе ждать `Retry-After`.
- **Регион:** до первого запроса администратор аккаунта должен указать регион в веб-приложении (иначе 403 `REGION_NOT_DECLARED`). Есть и 451 для неподдерживаемых регионов; Польша в документах не проверялась.

### 50M сплатов: три пайплайна (арифметика)

Допущения: G(n) = $0.04 + $0.008·(n−1) за запрос из n видов (пресса), G(32) = $0.288. С глубиной цена неизвестна, беру до +25 %: $0.36. Refined R = $5 даёт около 2M. Число видов на сплат взято из обычного 3DGS (Mip-NeRF 360 garden: около 185 видов дают около 5,8M гауссиан, порядка 30k на вид). Это прикидка, не данные World Labs.

| Pipeline | Arithmetic | Total |
|---|---|---|
| A. All on Atlas: draft world, then 2M chunks via Refined + ROI | per chunk 2×G(32) + R = $0.58–0.72 + $5 ≈ $5.6–5.7; 50M/2M = 25 chunks with zero overlap → $140–143; with 30–40 % overlap lost in merge → 33–36 chunks → $185–206; + draft ≈ $1 | **≈ $140–210 (140–210k cr)** |
| B. Atlas only for consistent views, local 3DGS training (no 2M cap) | 50M / ~30k per view ≈ 1,700 → take 2,000–4,000 views; /32 per request = 63–125 requests × $0.288–0.36 = $18–45; + ~10 Draft QA runs × $0.50 = $5 | **≈ $25–50** + local GPU |
| C. Restyle existing scan: atlasChisel with depth-only targets (32 per request = 128 slots), then local training or Refined | 2,000–4,000 views / 32 = 63–125 requests × (unknown Chisel price, if ≈ G(32) then $18–36); + local training $0 **or** + Refined 25–36 × $5 = $125–180 | **≈ $20–40** local / **≈ $145–220** cloud |

- **Главное по деньгам:** почти весь чек пайплайна A это $5 за каждые 2M в Refined. Генерация видов дешёвая. Экономичная архитектура такая: Atlas делает согласованные posed RGBD-виды (и Draft для контроля), а обучение и слияние идут у нас.
- Пайплайн A стоит примерно 19–21 бесплатный пакет по $10, пайплайн B примерно 3–5.

## Q5: Terms of Service (Last updated 12.17.26)

Пересказ, номера пунктов docs.atlas.worldlabs.ai/terms-of-service.md:
- **1.8 Accounts:** нельзя передавать или давать другим учётные данные аккаунта и API-ключи. Клиент отвечает за всё, что делается под его аккаунтом.
- **1.10(c)(iv):** запрещено обходить Rate Limiting, квоты использования и учёт кредитов (Service Credit metering).
- **1.10(d):** нельзя использовать сервис или выдачу для создания конкурирующих моделей и для конкурентного бенчмаркинга.
- **2.3(a) Low-Tier Access** (бесплатный, пробный, промо): выдача принадлежит World Labs. Клиенту остаётся отзываемая лицензия только на личное некоммерческое использование.
- **2.3(b) Eligible Paid Access** (платная подписка, Top-Up кредиты, платный API): выдача принадлежит клиенту, коммерция разрешена.
- **2.3(c):** права определяются типом доступа в момент генерации и потом не меняются.
- **2.6 Use of Data:** World Labs может обучать модели на контенте клиента. Отказ от обучения возможен только для контента из платного доступа (на весь аккаунт, в настройках, действует вперёд). Для бесплатного доступа лицензия безотзывная, без отказа, и выдачу World Labs может использовать как угодно.
- **2.7:** нельзя выдавать результат за сделанный иначе, по запросу надо указывать World Labs, водяные знаки и provenance не трогать.
- **4.2(b):** перепродажа и раздача доступа запрещены.
- Документация rate limits отдельно: несколько ключей не создают отдельных пулов мощности.
- В AUP (worldlabs.ai/aup) прямого пункта «один аккаунт на человека» нет.

**Вердикт про «50 бесплатных аккаунтов»: не делать.**
1. Это обход квот и учёта кредитов по прямому тексту 1.10(c)(iv); 2.10(b) и 1.11(a) дают право приостановить аккаунт и отозвать ключи.
2. Даже без бана выдача с бесплатных кредитов принадлежит World Labs и годится только для некоммерческого использования.
3. На бесплатной выдаче нельзя отказаться от обучения, а для сканов заказчиков это недопустимо.

Тесты на одном своём бесплатном аккаунте законны. Для продуктовой работы нужен платный аккаунт: Top-Up от $5 делает доступ платным по 9.23(b). Неясно, остаются ли «бесплатными» по 2.3(a) уже потраченные signup-кредиты на таком аккаунте; это не проверено.

## Q6: официальные инструменты

| Tool | What | License / version | Usable as our client? |
|---|---|---|---|
| github.com/worldlabsai/skills | skills `atlas-flythrough`, `atlas-splats`, `atlas-blender`, `worldlabs-cli`; one plugin for Claude Code (`claude plugin marketplace add worldlabsai/skills`) and Codex | Apache-2.0 | as method reference, yes. Skills tell the agent to build the scene in rounds of views (12–16 per room), then one Refined run, and not to quote prices before paid steps: our cost guard has to live outside them |
| `@worldlabsai/cli` | `worldlabs setup`, `tasks list`, `tasks run <task> --request f.json --json`, `operations wait/download` | Apache-2.0, **0.7.0** (npm 2026-12-07), Node ≥22 | yes, as a fallback executor from Python via subprocess |
| `@worldlabsai/client` | official JS/TS client | Apache-2.0, 0.8.0 | for the web part; no official Python SDK found on PyPI |
| MCP `https://api.atlas.worldlabs.ai/mcp` | OAuth, tools per task, `get_operation` waits ≤20 s, uploads ≤50 MiB images only | same prices as API | for manual tests from Claude; not for bulk |
| Atlas Blender extension (in skills repo, `atlas-blender/references/setup.md`) | posed images as cameras + point clouds, place targets, generate, splats; agent reaches Blender via Blender MCP | Blender 5.3+ | good for camera planning; heavy batches better through our own client |

- **Python-клиент:** писать свой тонкий клиент (около 300 строк: assets, tasks, operations, idempotency, backoff) дешевле, чем обёртывать CLI. Схемы брать из `api-reference/*.md` (там OpenAPI JSON).
- **Blender 5.3:** импортирует сплаты (PLY, SPZ, glTF) и рендерит их, но экспорта сплатов нет. PLY из Blender пишем своим скриптом.

## Q7: проверка утверждений прошлого агента

| Claim | Verdict | Source |
|---|---|---|
| Atlas API opened 2026-11-12 | VERIFIED (Atlas introduced 2026-09-01, released to web apps + API in November; post dated Nov 12) | worldlabs.ai/blog/atlas-paper, /blog/amd-announcement |
| Tech report 2026-12-08, 14B, open weights "early 2027" | VERIFIED as plan ("code and model weights in early 2027"); arXiv 2612.12474 | worldlabs.ai/blog/atlas-paper |
| AMD acquiring World Labs | VERIFIED: definitive agreement 2026-09-28; Dec 8 post says "now a part of AMD". $8.2B all-stock and close on 2026-11-16 only in press | worldlabs.ai/blog/amd-announcement; deeplearning.ai/the-batch |
| Blender 5.3 (2026-11-10) native splat import | VERIFIED feature (official release notes); date 10–11 Nov from press (Radiance Fields, CG Channel) | developer.blender.org/docs/release_notes/5.3/rendering |
| Spark 2.0 `.rad` LoD, `spark build-lod` | PARTLY: `.RAD` LoD + streaming (`paged: true`) real; tool is `npm run build-lod` in Spark repo (Rust), not `spark build-lod`; Spark 2.0 post 2026-04-14 | sparkjs.dev/docs/lod-getting-started |
| Darkroom + Splat Lens 2026-12-11 | VERIFIED by press; web-app only, no API endpoints | radiancefields.com/world-labs-adds-darkroom-and-splat-lens-to-atlas |
| atlasChisel 4 slots/target, 128/request, 1280×720, linear EXR | VERIFIED; note targetFrames schema allows 1–1440 but rollout fails over 128 | depth-guided-generation.md |
| posedImages2Splats Refined 2–512 $5, Draft 2–32 $0.50 | VERIFIED | posed-images-to-splats.md |
| `/api/v2/tasks:*` | VERIFIED (24 endpoints) | api-reference.md |
| CLI v0.3.0 | OUTDATED → 0.7.0 | registry.npmjs.org |
| 40+8 cr/frame | press-consistent ($0.04 + $0.008), not on a public official page | The Batch |
| 50+10 cr with depth; "≈$0.20 per Chisel batch" | UNVERIFIABLE | — |
| Free (800 cr/mo), Std 7,500, Pro 15,000 | Marble-era plans, irrelevant after 2027-01-08 | — |
| "Marble API: $1 = 1,000 cr" | WRONG for Marble ($1 = 1,250 cr); right for Atlas | docs.worldlabs.ai/api/pricing |

## Не проверено (пробелы)
- Официальные цены `atlasGenerate` (с глубиной и без), `atlasChisel`, `images2PosedRGBD`, `splats2Mesh`: они только в платформе после входа (вход запрещён брифом).
- Можно ли выбрать число сплатов (кроме 2M) и сколько их уходит в `regionOfInterest`.
- Принимает ли API поле `refine`, которого нет в JSON-схеме (`additionalProperties:false`), хотя гайд его описывает.
- Размер бесплатных кредитов по официальному источнику и разовые ли они. Поддерживается ли регион Польша.
- Реальные лимиты параллельности: опубликовано только «TBA».

Первый платный тест должен ответить на четыре вопроса сразу. Один `atlasGenerate` на 32 цели с глубиной даёт цену с глубиной (видна на Usage). Draft на тех же кадрах проверяет `refine:false`. Refined с ROI-коробкой показывает число сплатов и их распределение. Контекстом взять рендер скана (RGB+EXR из Blender) и так проверить, принимает ли модель рендеры.
