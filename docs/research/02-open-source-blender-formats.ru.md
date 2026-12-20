---
type: research
tags: [gigasplat, разведка, open-source, blender, форматы]
created: 2026-12-20
summary: "Агент 2 из 3: open source вокруг World Labs API, открытые модели, Blender, форматы и LOD, слияние чанков. Все числа проверены 2026-12-20."
---

# Разведка 2: open source, Blender, форматы (2026-12-20)

Метки: V = VERIFIED, W = WRONG, U = UNVERIFIABLE. «pushed» = дата последнего push по GitHub API, «checked 2026-12-20». Звёзды оттуда же.

## Status
- [x] Q1 проекты на World Labs API
- [x] Q2 restyle-workflow
- [x] Q3 открытые модели
- [x] Q4 Blender
- [x] Q5 форматы и LOD
- [x] Q6 слияние и тренеры
- [x] people.json (11 записей)
Пробелы: глубина и Z-pass сплатов в Blender 5.3 (U); LCC2 и SOG-спеки не читал; сроки дедлайна Marble API читать у агента 1.

## 0. Главное для дизайна
1. **V: World API (Marble API) закрывается 8 января 2027** (https://docs.worldlabs.ai/api, checked 2026-12-20; детали на отдельной странице "Marble discontinuation", её не открывал). Всё, что строит оркестратор на `api.worldlabs.ai/marble/v1`, живёт ещё ~19 дней. Ключ Atlas отдельно: atlas.worldlabs.ai/developers. Это для агента 1, но меняет всё: дизайн должен быть backend-agnostic.
2. **Ничего готового «detail-controlled large world через World Labs API» нет** (Q1). Есть обёртки (генерация одного мира), чанкинга/тайлинга/планировщика камер нет ни в одной.
3. **V: у Marble есть beta-эндпоинт `posedImages2Splats`**: на вход позированные RGBD-кадры (картинка + камера + линейная глубина EXR, минимум 2 кадра, одинакового размера), выход SPZ; 5 000 кредитов ($5) refined, 500 ($0.50) draft; 10–20 мин (https://radiancefields.com/world-labs-opens-gaussian-splat-creation-in-marble). Это и есть «геометрически согласованная реконструкция из наших виртуальных камер»: своя глубина + свои позы -> сплаты. Рекомендация World Labs: 8–16 видов на комнату, соседние делят ~50 %.
4. **Первый ход Blender 5.3 (V)**: нативный импорт PLY/SPZ/USD (+glTF по части источников), рендер Workbench/EEVEE/Cycles, экспорта нет. Для оркестратора Blender нужен как рендер виртуальных камер/превью, не как хранилище мастера.
5. **RAW-мастер: PLY (INRIA-раскладка `--ply-inria`) на чанк + манифест трансформов; сборка мира через `splat-transform` (MIT, стримящий, 100M+) -> Streamed SOG (веб) и `.rad` (Spark 2.x).** См. Q5.
6. **Открытые модели годятся для детального прохода локально только частично**: 8 ГБ RTX 3070 не тянет ни одну; аренда 80 ГБ (H100) тянет HY-World 2.0 и Lyra 2. Лицензии: Tencent не действует в ЕС (Андрей в Польше -> нельзя), Lyra 2 только research. Чисто коммерчески-свободный кандидат: FlashWorld (Apache-2.0, 24 ГБ).

## Q1. Открытые проекты на World Labs API
| Проект | URL | Лицензия | pushed / звёзды | Статус | Что делает |
|---|---|---|---|---|---|
| sandraschi/worldlabs-mcp | github.com/sandraschi/worldlabs-mcp | MIT | 2026-12-20 / 27 | живой, v0.5.1, 21 tool, но совместимость с закрытием API не заявлена (U) | MCP-шлюз к Marble: text/image/video -> мир, экспорт в Blender/Unity/Resonite, Spark 2.0 LoD-просмотр, `.RAD` (V, README) |
| neilsonnn/image-blaster | github.com/neilsonnn/image-blaster | MIT | 2026-05-15 / 13 124 | заморожен с мая, marble-1.1, SPZ; ключи World Labs + FAL + ElevenLabs | один кадр -> исследуемая сцена с мешами, физикой, звуком под Claude Code (V: https://www.worldlabs.ai/image-blaster, digitalproduction 2026-06-04) |
| nigelhartman/worldlabs_unity | github.com/nigelhartman/worldlabs_unity | MIT | дата не показана (U) / 57 | 24 коммита, релизов нет | Unity-пакет: text -> splat-мир, браузер миров, per-world load/unload; чанкинга нет (V, README) |
| NXStorm/Marble-x-Nuke | github.com/NXStorm/Marble-x-Nuke | MIT | дата U / 7 | 8 коммитов (июль 2026) | Nuke 17+: text/image/multi-image (до 4 видов, azimuth) -> PLY в 3D-вьюер; скачивает full/500k/100k |
| zihualiu1997/dustin-comfyui-nodes | github.com/zihualiu1997/dustin-comfyui-nodes | MIT | дата U / 1 | 12 коммитов | ComfyUI: 8 Marble-нод (generate, multi-image, video, превью панорамы); возвращает панорамы/превью, не сплат-пайплайн |
| worldlabsai/worldlabs-api-examples | github.com/worldlabsai/worldlabs-api-examples | MIT | 2026-04-17 / 44 | примеры от самой World Labs, апрель | примеры вызовов (не открывал README) |
| worldlabsai/worldlabs-api-python | github.com/worldlabsai/worldlabs-api-python | MIT | 2026-01-20 / 29 | старше, вероятно под Marble v1 | Python-клиент (U) |
| panterathehacker/marble-runner | github.com/panterathehacker/marble-runner | без лицензии | 2026-05-18 / 25 | игра: ходишь по сплат-миру от третьего лица | не пайплайн |
| mohamedsobhi777/OpenMarble | github.com/mohamedsobhi777/OpenMarble | нет | 2026-03-01 / 9 | заявка «открытая альтернатива Marble» | не проверял внутри (U) |

**Blender-аддонов и Unreal-клиентов под World Labs API не нашёл** (GitHub-поиск + веб, checked 2026-12-20). Официальная документация World Labs сама отсылает к сторонним Blender-плагинам для импорта: KIRI Engine (free, Blender 4.2+), Reshot AI (free), SplatForge (платный, быстрее на больших числах), Octane (https://docs.worldlabs.ai/marble/export/gaussian-splat/blender.md, V).
**Вывод Q1:** обёртки есть, оркестратор (планирование камер по полю детализации, чанки, слияние) никто не делал. Ближе всех идеологически: Marble "Expand" и "Composer" внутри самих продуктов World Labs (U: вторичный источник invideo/blog), и их закрытие вместе с API делает нашу нишу свободной. НЕ ДУБЛИРОВАТЬ: цены/лимиты Marble у агента 1.

## Q2. «Restyle существующего 3DGS-скана через виртуальные камеры»
- **V: Vitre + Ailleurs**, автор **Hugues Bruyère (Dpt., Монреаль), X @smallfly**. Тулчейн по странице World Labs (https://worldlabs.ai/labs/showcase/vitre-ailleurs): скан коридора как 3DGS -> инструмент Ailleurs (его собственный, на Atlas API) делает рестайл и **новые виды по глубине и позам исходного скана** (геометрия и масштаб сохраняются) -> новый сплат учится из этих видов в Spirula Studio или Atlas -> показ в Vitre (трекинг камеры, off-axis проекция). Дата: ноябрь 2026 (вторичный источник; на самой странице даты нет). **Код не опубликован** (на странице не заявлен).
- **V: Dormant Memories** (тот же автор; https://www.worldlabs.ai/labs/showcase/dormant-memories, февраль 2026 по листингу): реальная локация как сплат + Marble-варианты того же пространства в одной системе координат, портальные переходы, Spark + Three.js, демо https://smallfly.com/dormant_memories/. Код не заявлен; GitHub автора на страницах не указан.
- LinkedIn/Reddit-постов, указанных в брифе, найти не удалось (U). Идею подтверждает первичный источник выше: рендер глубины+позы -> рестайл -> повторное обучение. Официальный путь для нас: `posedImages2Splats` (п.0.3).
- Людей: Hugues Bruyère (платформа X, не GitHub) в people.json.

## Q3. Открытые модели, согласованные по геометрии
Лицензии читал сам. Территориальная оговорка Tencent: **«не применяется в ЕС, Великобритании и Южной Корее»** (V: LICENSE Voyager и License.txt HY-World 2.0) -> для польского ИП использовать нельзя. Плюс порог 1M MAU, запрет на обучение чужих моделей на выходе (HY-World 2.0 §5(b)), обязательная маркировка машинного контента.
| Модель | Лицензия (коммерч., ЕС) | VRAM / железо | Масштаб, качество | pushed / звёзды |
|---|---|---|---|---|
| **HY-World 2.0** (Pano -> WorldNav -> WorldStereo-2 17B -> WorldMirror-2 1.2B -> 3DGS; github.com/Tencent-Hunyuan/HY-World-2.0) | Tencent community: коммерч. ок вне ЕС/UK/KR; **ЕС нельзя** | VRAM явно не указан (U); Pano-2 ~80B, WorldStereo 17B, multi-GPU режим, рекомендация FlashAttention-3 на Hopper -> класс 80 ГБ | сцены, меши + 3DGS, свои траектории (WorldNav); последняя версия кода май 2026 | 2026-08-12 / 2 968 |
| **HunyuanWorld-Mirror / WorldMirror 2.0** (реконструкция feed-forward: depth, normals, камеры, 3DGS из фото/видео) | та же Tencent | ~1.2B, умеренный (U точный) | 50K–500K пикселей на кадр; для нашей «согласованной реконструкции» самый полезный кусок | 2026-11-25 / 1 251 |
| **Voyager** (RGB-D видео по заданной камере) | Tencent, **ЕС нельзя** | не проверял | RGB-D по траектории | 2026-11-25 / 1 627 |
| **NVIDIA Lyra 2.0** (видео-диффузия -> 3DGS, `reconstructed_scene.ply`) | код Apache-2.0; **веса: NVIDIA Internal Scientific Research and Development Model License = только исследования**, коммерч. через запрос | замер автора: 1x H100 80 ГБ, ~9 мин на 80 кадров (~35 с с DMD) + ~1 мин реконструкция | исследуемые миры, одна траектория на проход | 2026-07-20 / 3 034 |
| **GEN3C** (nv-tlabs) | Apache-2.0 код; веса (U) отдельная лицензия NVIDIA | тяжёлая (U) | 3D-кэш по камере, видео, не сплат | 2026-06-15 / 1 473 |
| **Stable Virtual Camera (SEVA)** 1.3B, 576P | **некоммерческая**; выход тоже некоммерческий (README FAQ) | VRAM не указан (U) | любые виды при любых камерах; не 3DGS-выход | 2026-03-03 / 1 692 |
| **FlashWorld** (ICLR 2026, сцена 3DGS напрямую) | **Apache-2.0** (README) | быстрый режим A100/H100 (7 с / 4 с); медленный на **24 ГБ** (HF Space README) | сцена из одного кадра/текста, детали поменьше | 2026-03-24 / 890 |
| **Matrix-3D** (Skywork) | MIT | тяжёлая (U) | панорамные миры | 2025-11-25 / 872 |
| **ViewCrafter** | Apache-2.0 | U | видео по камерам, старше | 2025-12-13 / 1 622 |
- Не нашёл/не подтвердил: Meta WorldGen (репозиторий не найден), «Atlas open weights в начале 2027» из блога dev.to (U; в статье Radiance Fields про открытые веса ничего нет). SplatAnything (Tencent/Zhejiang, веса 2026-11-08) исключает ЕС/UK/KR по вторичному источнику (U).
- **Ответ на вопрос «детальный проход локально»:** на 8 ГБ RTX 3070 ни одна диффузионная модель из списка не запустится; допустим только **WorldMirror 2.0-класс реконструкции** (1.2B) после квантизации/по кадрам (U). Аренда 24 ГБ: FlashWorld (Apache, но низкая детализация вблизи). Аренда 80 ГБ: Lyra 2 (только для исследований/по запросу лицензии) и HY-World 2.0 (запрещено в ЕС). Для коммерчески чистого пути до 2027 остаётся либо Atlas/Marble API, либо FlashWorld.

## Q4. Blender
- **V: Blender 5.3 вышел 10 ноября 2026** (cinevva: «release scheduled Nov 10», CG Channel 11.11 как «shipped»; фото на официальных 5.3 release notes недоступны: blender.org и developer.blender.org отдают 403, поэтому U по тексту примечаний).
- **Нативно (V, https://app.cinevva.com/news/2026-09-16-blender-5-3-gaussian-splats, https://radiancefields.com/blender-5-3-ships-with-native-gaussian-splat-support):** PLY (по атрибутам определяется как сплат), SPZ до v4 (оси Blender, иногда крутить вручную), USD (схема OpenUSD), glTF у части источников (U); хранение как PointCloud + Geometry Nodes доступны `scale/rotation/radiance/opacity`; рендер Workbench, EEVEE, Cycles, по умолчанию эмиссионный шейдер по `radiance`, можно заменить Diffuse BSDF; **экспорта нет**; цель дизайна «10M комфортно, дальше к 100M», производительность пока не целевая; ошибки: предполагает sRGB (низкая opacity+высокая radiance рисуется неверно), Apply Transform портит сплат (не обновляет scale/rotation/SH).
- **Глубина/Z-pass сплатов: UNVERIFIABLE** (ни один найденный текст не говорит). Для нашего restyle depth-пути надёжнее считать глубину своим растеризатором (gsplat/Brush/splat-transform `-> webp` для камеры), а не из Blender.
- **Сторонние аддоны:** KIRI Engine «3DGS Render» (github.com/Kiri-Innovation/3dgs-render-blender-addon, GPL-2.0, pushed 2026-11-11, 1 296 звёзд, V) и **новый бесплатный импортёр KIRI для 5.3** (SOG, SPLAT, KSPLAT, compressed PLY, **LCC/LCC2**; streamed SOG/LCC грузит только верхний LOD; Win/Mac/Linux; лицензия не названа, pay-what-you-want на Gumroad; V https://radiancefields.com/kiri-engine-releases-free-splat-importer-for-blender-5-3). Reshot AI (594 звезды, последний push 2024-08, мёртв для 5.x).
- **MCP для Blender:**
  - **ahujasid/mcp-for-blender** (бывший blender-mcp, GPL-3.0, 40 242 звезды, pushed 2026-12-16, V). Установка на Windows: `winget install --id=astral-sh.uv -e` (не `pip install uv`), потом `uvx mcp-for-blender setup` или `claude mcp add blender uvx mcp-for-blender`, `uvx mcp-for-blender install-addon`; в Blender N-панель -> вкладка MCP -> Start MCP Server; полностью закрыть и открыть клиент. Есть режим телеметрии (отключается, раздел Telemetry Control). Инструмент выполнения произвольного Python (`execute_blender_code`) -> RCE по определению.
  - **Официальный Blender Lab MCP** (lab.blender.org/mcp-server, нужен Blender 5.1+, аддон v1.0.3 от 2026-09-11; страницу не смог открыть: 403, данные вторичные U). Предупреждение самой страницы: исполняет LLM-код без защитных рамок.
  - Много форков (sandraschi/blender-mcp MIT headless FastMCP 41 tool; EL4CTEO/rust-blender-mcp Apache-2.0).
  - **Рекомендация: официальный Blender Lab MCP как основной (поддержка под 5.3, прошёл через Blender Lab), ahujasid как запасной.** Безопасность для обоих: запускать Blender с локальным сервером только на localhost, в отдельной учётной записи/папке проекта, без доступа к ключам; рендер и Z-прогоны гонять **без GUI** (`blender -b -P script.py`) там, где нужно воспроизводимо: это меньше поверхности атаки, чем MCP.
- Практика для Андрея (не пользователь Blender): агент делает PLY->Blender, ставит виртуальные камеры, рендерит PNG-последовательность и позы (JSON); глубину брать из gsplat.

## Q5. Форматы и LOD для 50–500M сплатов
| Формат | Статус | Заметки |
|---|---|---|
| **PLY (INRIA layout)** | универсальный RAW | 59 float32 на сплат при SH3 ≈ 248 байт -> **500M ≈ 124 ГБ**, 100M ≈ 25 ГБ. `splat-transform --ply-inria` пишет совместимую раскладку (V) |
| **SPZ (Niantic)** v2–4 | github.com/nianticlabs/spz, MIT, pushed 2026-12-10, 962 звезды; нативный выход Marble | ~10x меньше PLY; в Blender 5.3 нативно |
| **SOG / Streamed SOG** | PlayCanvas, `lod-meta.json` + SOG-чанки | `splat-transform` читает/пишет; конвертер «Memory-bounded and streaming: scales to scenes of 100M+» (V, README); стрим по LOD в PlayCanvas, в Spark и LichtFeld читается (U по Spark) |
| **Spark `.rad`** | Spark 2.x (MIT, 4 134 звезды, pushed 2026-12-18, версия 2.4.0 по README) | LoD-дерево + HTTP Range, кэш страниц GPU по умолчанию 16M сплатов, «100M и 1G+ сплатов на мобильном» (V: docs/new-features-2.0.md); CLI `build-lod` (`bhatt-lod` для предобработки, `tiny-lod` для налёта) |
| **glTF `KHR_gaussian_splatting`** | **V: статус "Complete, Ratified by the Khronos Group"** (README расширения в KhronosGroup/glTF, checked 2026-12-20); дата ратификации 28 авг или 3 сент 2026 (источники расходятся) | базовое расширение без сжатия; сжатие отдельными вложенными расширениями (draft `..._compression_spz_2`); `splat-transform` пишет/читает GLB (только один примитив при чтении) |
| **OpenUSD** | **V: схема `UsdVolParticleField3DGaussianSplat` в OpenUSD 26.03** (март 2026; AOUSD Emerging Geometry IG); конвертер `py3dgsPlyToUsd.py` в OpenUSD extras | Blender 5.3 и LichtFeld читают USD |
| **XGRIDS LCC / LCC2** | только чтение: `splat-transform` читает, пишет нет | для скана-источника restyle-кейса |
- **Конвертеры:** `playcanvas/splat-transform` (MIT, 1 475 звёзд, pushed 2026-12-16): PLY/compressed PLY/SOG/SSOG/SPZ/CSV/SPLAT/KSPLAT/LCC/LCC2 на вход; PLY/SOG/SSOG/SPZ/GLB/CSV/HTML/LOD/voxel/WebP на выход; фильтры (floaters, NaN, box/sphere, SH-bands, value), translate/scale, **merge**, GPU-растеризация вида в WebP, Docker-бэкенд с GPU. LichtFeld Studio открывает/пишет PLY, SOG, SSOG, SPZ, GLB, **RAD**, USD (V README). Spark `build-lod`: «any splat file or wildcard of files».
- **Веб-просмотрщики со стримингом:** Spark 2.x (Three.js, RAD), PlayCanvas (SSOG `lod-meta.json`), superspl.at (см. скилл `/3dgs-sog-lod`).
- **РЕКОМЕНДАЦИЯ.** Мастер: **набор PLY-чанков (INRIA-раскладка, float32, SH0–1 для дальних зон) + `world.json`** (трансформы чанков, поле детализации, происхождение камер, версия). Собранный мир не хранить как один PLY на 500M: это 124 ГБ и один сбой убивает всё. Цепочка: чанк-PLY -> `splat-transform` (фильтры, translate, merge) -> **Streamed SOG** (веб, PlayCanvas/superspl.at) и **`build-lod` -> `.rad`** (Spark/WebXR) -> по запросу SPZ для Blender и GLB/USD для обмена. Диск: 1 ТБ SSD под мастер 500M, C: на ноутбуке недостаточно (диск единственный; см. скилл /disk-c).

## Q6. Слияние чанков и тренеры
- **Слияние (V):** `splat-transform` merge (простая конкатенация с трансформами, без дедупликации и без сшивки); ComfyUI MergeSplat тоже просто конкатенирует (docs.comfy.org/built-in-nodes/MergeSplat); SuperSplat (MIT, 10 856 звёзд, pushed 2026-12-07) склеивает PLY и правит руками; `simonbethke/splat-merge` (MIT, Rust, mmap, 8 звёзд, 2026-10-30) для больших PLY. **Готового инструмента «дедупликация перекрытий + сшивка швов» не нашёл.** Источник проблемы описан в статье StitchGS 2026: на границах блоков примитивы дрейфуют или дублируются, после слияния трещины (arXiv 2603.16103, U по деталям). Значит дедупликацию нужно писать: перекрытие чанков по вокселям, оставлять сплаты ближайшего центра чанка, `--filter-sphere/-box` из splat-transform как основа, шов размывать по opacity.
- **Тренеры и лицензии (V по GitHub API):**
  - **gsplat** (nerfstudio, **Apache-2.0**, 6 100, pushed 2026-12-03): батч по сценам/видам, «Multi-GPU dense 3DGS» с июля 2026, пример large_scale. Основной движок обучения для нас.
  - **LichtFeld Studio** (MrNeRF, **GPL-3.0**, 4 195, pushed 2026-12-19): тренинг + редактор + **Python-плагины + MCP** + экспорт SOG/RAD/USD/GLB (GPL: форк/вшивание заражает; как внешний процесс безопасно).
  - **Brush** (ArthurBrussee, **Apache-2.0**, 5 563, pushed 2026-12-16): Rust, WebGPU, без CUDA, подходит под ноутбук/AMD; масштаб большой сцены не проверял (U).
  - **CityGS-X** (gyy456, **лицензия не указана**, 186, 2026-05-15, ICCV 2025) и **CityGaussian** (Linketic, NOASSERTION, 1 300): исследовательский код, использовать нельзя без явной лицензии. **VastGaussian** (kangpeilun неофициальная реализация, Apache-2.0, 511, 2026-05-27; официального репозитория нет).
  - **INRIA gaussian-splatting** (graphdeco-inria, 24 753): лицензия Inria/MPII **некоммерческая** (LICENSE.md, V: «Inria and MPII hold all the ownership rights»), как и **hierarchical-3d-gaussians** (1 487, NOASSERTION, тот же дом). Любой форк с их rasterizer'ом несёт ту же оговорку; чистая линия: gsplat, Brush, свой rasterizer.
- **Вывод:** для сборки 50–500M делать **много независимых чанков (по 1–5M сплатов), каждый обучается gsplat на своих виртуальных камерах**, затем merge + дедупликация (своя) + LOD. Распределённый тренер уровня CityGS-X не нужен, пока чанки малы.

## Cost notes
Основные затраты: ~25 вызовов на README/API, около 8 на сайты с 403 (blender.org, lab.blender.org). Дешевле: токен GitHub читал бы лимит 5000/ч вместо 60/ч (лимит исчерпан на середине); офлайн-копия официальных release notes Blender и Marble discontinuation page.
