# Steam Deck OLED · инженерный справочник

[Реестр экспериментов, решений и открытых проверок](EXPERIMENTS.md)

## Точка отсчёта

CUSA00190 v01.81, Linux x86-64, Vulkan RADV. Игровой профиль использует внутренние 30 FPS, глубину очереди 1, 720p и LOD 50%. Запись игры пользователя и автоматический маршрут имеют разные сохранения. Для обычной игры служит постоянная директория player-unrecorded. Запрос стенда в Gaming Mode обрабатывается отдельной веткой скрипта запуска. Предел температуры 80 °C действует и при игре без записи.

## От игры до экрана

Launcher читает launcher.json и settings.ini. run.py подготавливает адресное пространство игры, системные библиотеки и патчи для соответствующей версии eboot. src/probe.c устанавливает проверяемые по сигнатурам хуки. Игровой код x86-64 исполняется непосредственно. GNM-команды обрабатываются графическим бэкендом shadPS4. DrawPipe готовит вызовы, Rasterizer сопоставляет текстуры и состояния, Scheduler отправляет команды Vulkan. VideoOut и Presenter участвуют в выводе. Время CPU-потока на draw и загрузка GPU от sysfs не дают длительности отдельного GPU-прохода.

## Подготовка шейдеров

scripts/shader_catalog.py связывает каталог с SHA-256 eboot, версиями сериализации pipeline и профилем шейдеров. Индекс описывает длину и CRC32 каждого файла. Ключи, SPIR-V и метаданные можно поставлять вместе с портом. Драйверные бинарники создаются локально. При первом запуске прогрев завершается до входа на уровень. Измерять отдельно время прогрева и capture-compile-stages.log. Общий compile-stages.log включает и запуск. В точке 2 главы 6 компиляция за 138,7 мс произошла до пролёта. Сходство с игровым кадром за 142 мс оказалось ложной зацепкой.

На точке 3 главы 6 добавились 452 ключа, 270 SPIR-V и 270 файлов метаданных. Суммарно 8294 наблюдавшихся варианта. A/B/B/A на одном маршруте дал 25/1/1/24 кадра дольше 50 мс. B полностью прогрелся за 38,79 и 38,59 с, A1 за 36,49 с. Старый каталог породил 727 и 715 строк диагностики этапов во время маршрута, новый — ноль. Число строк не равно количеству pipeline. Новый уровень, эффект или комбинация материалов всё ещё могут потребовать компиляции. Для объединения наборов сверять совпадающие имена по содержимому и профилю. На Кассандре встречались конфликты. [Измерения](escape-catalog-results.json)

При новом runtime-варианте дорогим этапом бывает драйверная компиляция fragment shader. GPL используется для связывания новых вариантов, известные pipeline прогреваются обычным способом. Перевод всей начальной компиляции на GPL увеличивал загрузку GPU примерно на семь процентных пунктов. Кеш на промахах бинарников не дал повторяемого выигрыша. [Данные](evidence/deck-pipeline-optimization-latest.json)

## Подгрузка, память и синхронизация

- В отдельных длинных кадрах одновременно встречались загрузка более гигабайта текстур, регистрация сотен изображений и компиляция. Например, в ручной записи на 292,73 с — 1159,6 МБ, 561 изображение и 72,1 мс синхронной компиляции в интервале с кадром 1180 мс. Смена главы исключает прямое A/B. [Разбор](evidence/deck-player-review-gpl-new-levels-20261118.json)
- Внутри vmaCreateImage наблюдалось выделение блока 256 МиБ: 75,979 мс из 76,9 мс создания. Предварительный пул изображений с поправкой на свободное пространство в GC устраняет часть дорогих аллокаций. Испытание блоков 64 МиБ повысило их частоту. Бюджеты RSS, VMA, swap и выделенной VRAM на UMA считать раздельно. Рабочая комбинация включает пул изображений 4096 МиБ и резерв staging порядка 504 МиБ. Сам по себе увеличенный staging ухудшал p99 в одном сравнении. [Пул изображений](evidence/deck-image-allocation-latest.json) · [Staging](evidence/deck-staging-allocation-latest.json)
- REA для этого eboot связывает 0x2cf010 с синхронным загрузчиком, 0x2d08d0 с установкой адреса текстуры, 0x2cf560 с запросом mip и 0x2cfdb0 с commit. Смена дескриптора может предшествовать завершению GPU-копии. Для частичных mip адрес ребазируется с учётом размера полной цепочки и выделенного диапазона. Ошибка в этом условии превращает предварительное чтение пикселей в чтение неготовой памяти. Подготовка с ограниченным бюджетом по точному описанию была проверена, устойчивого снижения рывков не показала. [Контракт REA](evidence/mip-address-contract.json) · [Результат](evidence/deck-texture-ready-latest.json)
- ConstantRing::Retire на улицах главы 5 делал до 21 тысячи запросов таймлайна за поздний кадр. Проверка наличия опубликованных отметок до обращения к драйверу сокращает лишние системные вызовы. Изменение публикации stamp при неизменном конце кольца вернуло миллионы запросов, на поездах p99 вырос с 48,675 до 52,815 мс. [Исследование и откат](evidence/deck-ch5-cpu-optimization-latest.json)

## Управление и изображение

SDL и Steam Input передают обычный геймпад, задние лепестки посылают View с направлением. Для OWL физические касания и эмулируемые жесты следует проверять отдельно. Ненулевые команды моторов в игре и успешный ответ SDL сами по себе не доказывают, что устройство завибрировало. Профиль использует усиление 200%. Короткая очередь и ожидание окончания подачи снижают задержку. Физический input-to-photon на OLED фотодиодом не измерялся. [Профиль задержки](evidence/selected-latency-profile.json)

Для интерфейса и роликов критично разделять координаты нативной композиции, размер 3D-сцены и размер поверхности Gamescope. При тесте проверять боезапас, маркеры у обоих краёв и полноэкранное видео. В главе 7 зафиксирован отдельный краткий шум сцены и оружия. Подтверждённый кадр имеет период 128 пикселей по обеим осям. Причина открыта. Чистый соседний кадр и стабильный FPS недостаточны для признания исправления. [Карточка дефекта](evidence/issue.json)

## Интерпретация тестов

1. Проверить идентификатор сборки, snapshot, настройки, длительность, кеш, разрешение, LOD, стартовую позу и фактически открытые ресурсы. Меню может перескочить в эпилог с той же последовательностью кнопок. Сопоставить скриншот выбора и скриншот игрового мира.
2. Отделить ролик, меню, загрузку, реальное перемещение и полёт тестовой камеры. Камера меняет вид, но не телепортирует игрока и не активирует все триггеры стриминга. В главе 6 сдвиг старта на шесть секунд сдвинул задержку с 2,5 до 8,6 с в обоих повторах. Следующая проверка — активировать камеру при исходной позе, отдельно запустить движение и поворот.
3. Сравнивать A/B/B/A по p95, p99, максимуму, числу кадров >50 мс, памяти и температуре. Длительность отдельного аллокатора может входить в более крупную зону. Статистика за пять секунд не раскладывает один кадр на независимые слагаемые. Для атрибуции нужны монотонные временные метки.
4. Плоский perf report использовать с --call-graph none. На сохранённой записи главы 6 обработка заняла 0,4 с. Исходный perf.data сохраняет стек. Для GPU нужны Vulkan timestamps. Проверять эффект вне RenderDoc и тяжёлых CPU-трасс.
5. Автопрогон закрывает игру после записи, сохраняет артефакты в отдельный каталог и исключает прогресс пользователя. Для очистки сохраняемых данных проверять копию на D: и отсутствие активной записи. Ручной запуск требует команды игрока.

## HDR и вывод

Исходная игра формирует SDR-изображение. Из BlackPope215 перенесён режим вывода HDR10: тональная кривая, Rec.2020, передаточная функция PQ и отдельная обработка яркости меню. На Steam Deck Vulkan-поверхность должна предложить HDR10/ST2084 и 10-битный формат. Успешное создание HDR swapchain и статус активного приложения в Gamescope проверяются отдельно от тестов FPS. Определять режим по фото экрана или яркости UI недостаточно. [Исходный коммит](https://github.com/BlackPope215/killzone-shadowfall-pc/commit/43c48e6a14a719b186c5dc288e168abd7bacc368)

## Другие серии за 19 ноября

В эпилоге в четырёх полётах с вариантами копирования p99 оставался около 33,5 мс, кадров дольше 50 мс было ноль во всех вариантах. На Кассандре изменение резерва дало 3 и 2 таких кадра у A, 2 и 2 у B, с тем же p99. В главе 5 повторное использование изображений уменьшило число кадров >50 мс с 10/9 до 8/7, при этом p99 вырос с 44,6 до 45,1 мс. Для общего игрового профиля эти серии отдельного выигрыша не доказывают. В главе 7 изменение хвоста кольцевого буфера проверялось на участке, где контроль уже держал 33,5 мс по p99.

[Покадровые сводки девяти четырёхпроходных серий](nov19-experiments.json) содержат идентификаторы исходных прогонов. Для повторения открыть plan.json соответствующего каталога в environment/logs/deck-bench и проверить build, env, порядок и выбор контрольной точки. Флаг flight_verified подтверждает движение камеры, проверка конкретной локации требует сопоставления изображений.

## Архив результатов

- [blackpope-review-20261117](evidence/blackpope-review-20261117.json)
- [campaign-timed-pipeline-coverage](evidence/campaign-timed-pipeline-coverage.json)
- [cassandra-checkpoint-catalog-conflicts](evidence/cassandra-checkpoint-catalog-conflicts.json)
- [deck-ch5-cpu-optimization-latest](evidence/deck-ch5-cpu-optimization-latest.json)
- [deck-gpl-cache-compatibility](evidence/deck-gpl-cache-compatibility.json)
- [deck-image-allocation-latest](evidence/deck-image-allocation-latest.json)
- [deck-mip-flight-latest](evidence/deck-mip-flight-latest.json)
- [deck-pad-capabilities-20261117](evidence/deck-pad-capabilities-20261117.json)
- [deck-pipeline-optimization-latest](evidence/deck-pipeline-optimization-latest.json)
- [deck-player-review-gpl-new-levels-20261118](evidence/deck-player-review-gpl-new-levels-20261118.json)
- [deck-rumble-boost-installed](evidence/deck-rumble-boost-installed.json)
- [deck-staging-allocation-latest](evidence/deck-staging-allocation-latest.json)
- [deck-texture-ready-latest](evidence/deck-texture-ready-latest.json)
- [issue](evidence/issue.json)
- [mip-address-contract](evidence/mip-address-contract.json)
- [selected-latency-profile](evidence/selected-latency-profile.json)

### OLED display regression · 20 November

Gamescope accepted HDR10 ST2084 with A2B10G10R10 for 720p and 800p. The display transform expands the SDR picture. The 540p SDR control and both HDR sessions reached the game and returned zero frames above 50 ms during each 12-second sample. Physical panel brightness and control latency were not measured. See [WSI and runtime evidence](evidence/display-validation.txt).

### Native display tab and game-owned frame pacing · 20 November

The main-menu and campaign-pause Display tabs include the same loose GUM resource. The launcher generates the extra selectview from the installed game into the current user's native-menu folder. The app0/hostapp mapping exposes individual generated pages. A choice opens a size-specific confirmation page, records the preset and applies it on the following launch.

For CUSA00190 1.81 the script registration resolves Get30FPSLock to image+0x8efde0 and Set30FPSLock to +0x8efdf0. The getter reads profile+0x20355. The setter sets a dirty byte at +0x21e50 on change. The default-setting method clears the option. The frame policy at +0xd67bb0 reads the profile pointer at image+0x3c67718, checks game state and selects either 60 or the float 30.0 at image+0x14dbf8c. The render-device setter at +0x2fb330 stores the selected rate at device+0xc28. Device pointer is at image+0x3a3fa68. Addresses are image-relative for this build. The benchmark validates the getter signature before sampling. The menu sample returned flag=1/target=60, the chapter 6 capture samples returned flag=1/target=30. The game's video-out flip rate parameter was 0 in both cases.

Only the game serializes the setting. In KZPP profile version 0x170 the saved byte at 0x2024d changed consistently from 0 to 1 in both arms after migration. The player wrapper uses the header and that byte as read-only confirmation. A per-profile completion marker prevents re-enabling an option the player later turns off.

The native profile runs with a 60 Hz guest VBlank and no VideoOut frame limiter. At flip rate zero the optional immediate-present path services ready requests between guest VBlanks. It continues emitting ordinary VBlank events. Frame generation and the Gamescope limiter are disabled during comparative measurements. See [measured runs](evidence/native-pacing-ab.json).

On the verified Escape checkpoint 3 flight (70 seconds, warm cache, 720p, LOD 50%), the old 30 FPS host cap produced p99 33.47/33.52 ms with 3/2 frames above 50 ms. Native-only pacing with VBlank-quantized presentation produced p99 50.32/50.37 ms and 173/194 frames above 50 ms. In the B/C/C/B follow-up, immediate presentation reduced p99 to 45.93/46.03 ms and long frames to 4/5. C increased frames above 35 ms versus B. Prefer the old profile for minimum variance, or C to honor the game's own frame pacing without an additional host cap. These captures do not measure controller latency.

For the Steam shortcut, bench/player-build.sha256 selects the installed build. Matching bench/native-display-build.sha256 opts that build into the integrated menu and game-owned pacing. This prevents applying the migration to an older executable. The controlled A/B harness sets the switches explicitly on disposable snapshots. To reproduce the old pacing profile, select its build and restore its settings.ini from bench/native-menu-migration-backup. Backups include the pre-migration player profile. Restoring the entire profile after playing would also revert subsequent progress.

## Campaign performance goal and four-hour triage

Target stable native 30 FPS on Steam Deck OLED at 720p and 50% LOD with ordinary VBlank, low input latency, intact presentation and OWL controls. Stable 28 FPS is acceptable in individual heavy scenes when pacing, image quality and input response hold. Every four hours survey the 19 points in the priority plan on the same build. Use separate coverage passes for the remaining playable starts. Keep the player save isolated, stop above 80 C and close the game between runs. A live survey owns the Deck until completion. Resume missing routes before starting another sweep. For a terminal Gamescope foreground failure, prepare a fresh Steam launch of that point using deck_focus_retry_plans.py. Preserve the failed manifest and include only valid captures in FPS rankings. Record inaccessible cards, duplicate spawns, missing captures and out-of-bounds flights as coverage gaps. Confirm the card inventory in the actual chapter menu. The default four slots per chapter are candidates, not proof of completeness.

Rank confirmed gameplay frames across the entire campaign before selecting an optimization. First investigate freezes of at least 100 ms, then 50 to under 100 ms, then over-budget frames below 50 ms. Within each tier sort by worst frame and recurrence, with timestamp, checkpoint, p95, p99 and counts above 50 and 100 ms. These are triage cutoffs; the frame budget is 33.33 ms. Keep cold and warm cache results labeled. Separate menu, video, loading, flight activation and native camera restoration, and report playable streaming hitches. Reproduce the leading event on its verified route; collect detailed CPU/GPU profiles there, use REA when needed, validate changes in alternating A/B/B/A and include input latency and image checks before merging. Preserve relevant traces and use existing retention for superseded captures.

## Глава 4, On Vektan Soil, проверка охвата

В серии `full-campaign-20261120-192014` сценарий `chapter-04-checkpoint-01` выбрал карточку On Vektan Soil (setup-010.png). На снимках route-003.png и route-006.png видны городские конструкции с высоты. В конце появляется надпись CHECKPOINT. Пик 55,70 мс и p99 36,95 мс характеризуют этот пролёт. Покрытие боя у статуи остаётся неподтверждённым. Для проверки боя нужен отдельный наземный старт с визуальным подтверждением противников и боя. Для сравнения доступен сценарий tools/deck-scenario-patriot-combat-owl.json с сохранением patriot-20261116-190613.

### Prologue streaming hitch at 42 seconds

Evidence directory: `environment/logs/deck-bench/full-campaign-20261120-192014`. Chapter 1 selections 1 and 3 returned to the same camera origin. Use the latter as a repeat of point 1 when studying this hitch and exclude it from mission coverage. Both cold runs show a cluster on the 40–45 s flight segment. Peak frame times were 473.91 and 120.68 ms. Summed excess above 33.33 ms within this window was 1174 and 946 ms. Process VmSwap rose by approximately 302 and 257 MiB. These counters establish temporal association only.

Comparing adjacent telemetry samples nearest the 35, 40 and 45 s boundaries, summed kernel-mode ticks of surviving game-process threads per wall second rose from 65 to 73 in run 1 and from 51 to 65 in the repeat. The main process thread, GPU command processor and draw recorder accounted for most kernel ticks. Thread ticks measure CPU execution and omit blocked time. Attribute the delay using aligned flip boundaries, CPU/GPU zones, process faults, memory PSI and swap I/O. Keep collector RSS separate. Evaluate any fix in uninstrumented alternating runs on the same route.

### Размер пакета загрузки в главе 9, 21 ноября 2026

Сравнение одной пары на одном маршруте с резервом изображений 4096 МиБ. Исходные каталоги в environment/logs/deck-bench — rdc-image-reserve-control-20261121-082338 (128 МиБ) и rdc-upload-256-20261121-082931 (256 МиБ). Для всего окна использованы metrics.json. Для отдельных кадров использован capture-game.log.

При увеличении порога DrainUploadBurst со 128 до 256 МиБ количество вызовов Finish в тяжёлом кадре снизилось с двух до одного, их суммарное время с 120,9 до 61,5 мс. Ожидание host copies выросло с 22,9 до 117,0 мс. Счётчики могут перекрываться. Время самого кадра выросло с 204,9 до 249,7 мс. В измерительном окне p99 вырос с 59,94 до 67,33 мс, доля кадров дольше 50 мс с 7,90 до 11,63%. Основания для перевода профиля на 256 МиБ отсутствуют. Разброс между повторениями и причинность изменения ожидания host copies требуют отдельной проверки. Replay второго захвата прошёл отдельно после изменения проигрывателя.


### Полный захват RenderDoc 2026-11-21, 301 предъявление

Архив расположен в `environment/logs/deck-bench/rdc-rtx-vma-300-20261121-111452/20261121-111452-rdc-rtx-vma-300`. Для воспроизведения вывода используйте `slow-frames.json`, `trace.tracy`, `present-analysis.json` и `capture-game.log`. Время кадра под полным захватом включает накладные расходы записи. Для оценки игрового FPS нужен контрольный прогон.

- Кадр 31 лидирует по интервалу Tracy (8934,96 мс). Между соседними Present прошло 6547,82 мс. Внутри одного sceGnmSubmitDone первое ожидание заняло 350 нс, второе, после отправки, заняло 6497,53 мс при GOW3_SUBMIT_DONE_WAIT=1.
- Самая длинная пауза между Present приходится на 180 → 181 (7464,57 мс). За это окно журнал порта насчитал 4477,5 мс в обработчиках записи в защищённые страницы. Вызов IteratePages на потоке 6 длился 4476,82 мс. Вложенный IsRegionModified начался через 230 нс и длился 140 нс. Причина последующего ожидания остаётся открытой.
- Для проверки передачи запроса между потоками профилировочная сборка b6e6d123 добавляет BufferReadbackRequest и BufferReadbackExecute. Сопоставляйте значения зон внутри одного времени жизни запроса, поскольку адрес локальной переменной используется повторно. Разность начал включает захват мьютекса отправки и ожидание исполнения. Запросы, выполненные по пути assume_locks, проходят напрямую.
- Для отбора кадров объединяйте верхние позиции по интервалу Tracy и по интервалу Present. В этой записи при двух позициях по каждому критерию получаются 31, 180 и 181. Для анализа GPU-причин обрезайте зоны по границам выбранного интервала. За полный интервал 180 → 181 покрытие Deferred Vulkan batch составило 32,69 мс. Время вне этих зон остаётся неклассифицированным.
- В архивной telemetry.json время относительное. Для проверки совмещения с Present сравнили пары одновременных значений VmRSS и VmSwap с capture-memory.jsonl. Среди 76 возможных смещений выделили общий внутренний участок паузы 180 → 181 длительностью 2,633 с. За него системный memory PSI full вырос на 626 мс. Это подтверждает давление на память при полном захвате. Длительность ожидания подкачки конкретным потоком остаётся неизвестной. В новых записях используйте monotonic_ns и разности счётчиков major faults по Linux TID.
- Счётчик readback в строке Stall измеряет ожидание TextureCache. Для синхронной команды BufferCache используйте зоны BufferReadbackRequest и BufferReadbackExecute. В архивной записи эти зоны отсутствуют.
- Вызов vkQueueSubmit длительностью 1024,77 мс целиком приходится на интервал 80 → 81 (1573,72 мс). Его перекрытие с интервалом 81 → 82 (6328,12 мс) равно нулю. Для атрибуции используйте пересечение временных интервалов.


### Пролог, переход к обучению ходьбе

Архив серии A/B/B/A находится в `environment/logs/deck-bench/prologue-preload-control-abba-20261120-211137`. В `plan.json` A включает `GOW3_TEXTURE_PRELOAD=1`, B отключает предзагрузку. Сборка одна, кеш холодный. В `campaign-priorities.json` статистика охватывает активные участки полёта. В порядке A1/B1/B2/A2 число кадров дольше 50 мс составило 43/66/62/44 при 1926/1907/1911/1934 кадрах. Для этого маршрута предзагрузку следует сохранить.

Ориентир для сравнения A1 и B1 — `route-005.png` около 43-й секунды. Видны городская панорама, прожекторы и подсказка «Move L to Walk». Ближайшие пики MangoHud составили 153,349 и 268,106 мс. В `capture-game.log` строка `Frame stats` для соответствующего окна подтверждает 153,4 и 268,1 мс и нулевое синхронное ожидание компилятора в обоих случаях. В A1 за 42,432–42,995 с системный счётчик memory PSI full вырос на 53,247 мс, major faults процесса игры — на 0. Причина конкретного кадра остаётся открытой.

В диагностической сборке с `GOW3_FRAME_STATS=1` строка `Window peak` содержит монотонное время конца кадра и дельты счётчиков на самом длинном кадре пятисекундного окна. При разборе проверьте отклонения времени и длительности в `port_peak_candidates`. Суммы ожиданий разных потоков могут перекрываться. Проверка этого сопоставления на новой игровой записи ещё требуется.

### Глава 5, контрольная точка 3: пакет загрузки и временные буферы

В архиве `environment/logs/deck-bench/deck-plan-ch5-upload-abba-20261118-221153` сборка, настройки и маршрут совпадают. Единственное различие среди overrides — GOW3_TEXTURE_UPLOAD_BATCH_MB. В порядке A/B/B/A (128/256/256/128 МиБ) худшие кадры MangoHud заняли 351/757/535/407 мс. При 256 МиБ порт завершал три пакета вместо пяти. В худших кадрах новые staging-буферы занимали 504 и 416 МиБ против 272 и 232 МиБ при 128 МиБ. Вложенное время выделений составляло 417 и 274 мс против 77 и 112 мс. Сохранить 128 МиБ для этого маршрута. Сумма новых выделений за кадр и пик резидентной памяти — разные измерения.

В архиве `environment/logs/deck-bench/deck-plan-ch5-copy-wait-abba-20261119-130510` сравнивались две сборки с одинаковыми overrides. В окне 2–4 с превышение бюджета 33,33 мс по всем кадрам составило 472/230/203/189 мс в порядке A1/B2/B3/A4. Выигрыш B относительно первого A не повторился относительно последнего A. Оба A использовали один бинарный файл. В A1 два соседних долгих кадра скопировали 905,3 МиБ, в A4 — 920,2 МиБ. В A4 выделение 168 МиБ произошло в кадре перед пиком. Для оценки изменения сопоставлять всю подгрузку, затем проверять худший кадр полного маршрута. Причина различия стоимости выделений между повторами остаётся открытой.

### Поиск и повтор длинных кадров

1. Для обхода и A/B используйте `profile=none`. Стенд сохраняет покадровый MangoHud CSV и `episodes.json` с десятью самыми длинными кадрами от 50 мс. Перед выбором цели проверьте фазу по сценарию и снимкам. 33,33 мс остаётся бюджетом кадра.
2. Для повторного прохода используйте `profile=renderdoc`. Стенд отправляет один запрос после первой свежей строки MangoHud дольше 50 мс. При запаздывании CSV используйте `frame_capture_s` из оценки начала события в `capture_candidates`. Сверьте позу камеры и содержимое кадра. Запрос относится к следующему кадру. Запись MangoHud поступает после измеренного кадра.
3. Для повторного CPU/GPU-профиля используйте `profile=tracy` и параметр сценария `"tracy_window": {"start_s": 1, "seconds": 8}`. Окно должно целиком входить в маршрут. Стенд экспортирует `tracy-cpu.csv` и `tracy-gpu.csv`. Для конкретного рывка сопоставьте зоны с его интервалом в Tracy. При сравнении суммарного времени и числа вызовов учитывайте вложенность зон и потоки.
4. Для подтверждения выигрыша повторите A/B с MangoHud на одинаковом маршруте. RenderDoc сохраняет диагностический кадр для разбора GPU. Его время зависит от захвата.

Полный захват оставлен для явно заданного `renderdoc_full_route: true` в экспериментальном сценарии. Для обычного обхода используйте сценарий без этой опции.
