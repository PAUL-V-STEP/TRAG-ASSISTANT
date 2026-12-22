# Сводка прогонов DEV2

Вариант: v3, вопросов: 100, коммит: 66c2dd5f2e97c88dc2bb42d165b43495fa59565a
SHA-256 набора: 2a3a86a2e26592c2a083494babb8f254135aab39609715690fd2c46779d5e2e1
Строки по пунктам: facts, with_question

- Прогон 1: верных 75 из 100 (direct 34 из 49, hybrid 13 из 21, none 28 из 30); ложных direct 0; none с вызовом модели 10; confirm_unavailable 0
- Прогон 2: верных 76 из 100 (direct 34 из 49, hybrid 14 из 21, none 28 из 30); ложных direct 0; none с вызовом модели 10; confirm_unavailable 0
- Прогон 3: верных 76 из 100 (direct 34 из 49, hybrid 14 из 21, none 28 из 30); ложных direct 0; none с вызовом модели 10; confirm_unavailable 0

Сумма верных: 227 из 300
Неустойчивых вопросов: 1 (n028)

## Решения по пунктам ответа

- d049 (прогоны 1, 2, 3): ожидалось hybrid/qa010. Получено: hybrid/qa010/confirm_item; hybrid/qa010/confirm_item; hybrid/qa010/confirm_item
- e011 (прогоны 1, 2, 3): ожидалось hybrid/qa010. Получено: hybrid/qa010/confirm_item; hybrid/qa010/confirm_item; hybrid/qa010/confirm_item
- e014 (прогоны 1, 2, 3): ожидалось hybrid/qa043. Получено: hybrid/qa043/confirm_item; hybrid/qa043/confirm_item; hybrid/qa043/confirm_item
- e016 (прогоны 1, 2, 3): ожидалось hybrid/qa046. Получено: hybrid/qa046/confirm_item_switch; hybrid/qa046/confirm_item_switch; hybrid/qa046/confirm_item_switch
- n024 (прогоны 1, 2, 3): ожидалось hybrid/qa014. Получено: hybrid/qa014/confirm_item; hybrid/qa014/confirm_item; hybrid/qa014/confirm_item
- n030 (прогоны 1, 2, 3): ожидалось hybrid/qa050. Получено: hybrid/qa050/confirm_item; hybrid/qa050/confirm_item; hybrid/qa050/confirm_item

## Неверные решения

- d002 (прогоны 1, 2, 3): Когда наступает очередное первое плановое обслуживание, если считать и месяцы, и часы гидросистемы? Ожидалось direct/qa002. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- d004 (прогоны 1, 2, 3): В какие два сезона года назначают сезонное обслуживание этой машины? Ожидалось direct/qa004. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d006 (прогоны 1, 2, 3): Какая зимняя и какая обычная нормы времени указаны для ежедневного обслуживания? Ожидалось direct/qa006. Получено: hybrid/qa006/confirm_intent; hybrid/qa006/confirm_intent; hybrid/qa006/confirm_intent
- d007 (прогоны 1, 2, 3): Какая полная норма времени указана для ТО-1 с разбивкой на собственные работы и ЕО? Ожидалось direct/qa007. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d008 (прогоны 1, 2, 3): Какая полная норма времени указана для СО с разбивкой на собственные работы и работы ТО-1? Ожидалось direct/qa008. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d009 (прогоны 1, 2, 3): Что именно входит в ежедневное обслуживание: подготовка, работы после смены и обработка фургона? Ожидалось direct/qa009. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d013 (прогоны 1, 2, 3): Сколько минимум должен работать насос без нагрузки, чтобы прогреть гидрожидкость? Ожидалось direct/qa013. Получено: hybrid/qa013/slot_soft; hybrid/qa013/slot_soft; hybrid/qa013/slot_soft
- d015 (прогоны 1, 2, 3): Какая рекомендованная частота мойки фургона и в каком случае её проводят каждый день? Ожидалось direct/qa015. Получено: hybrid/qa015/slot_soft; hybrid/qa015/slot_soft; hybrid/qa015/slot_soft
- d016 (прогоны 1, 2, 3): Какие средства и принадлежности перечислены для санитарной уборки фургона? Ожидалось direct/qa016. Получено: hybrid/qa016/confirm_intent; hybrid/qa016/confirm_intent; hybrid/qa016/confirm_intent
- d025 (прогоны 1, 2, 3): Перечислите сезонные операции автолифта вместе с их нормами времени. Ожидалось direct/qa025. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d026 (прогоны 1, 2, 3): Какая норма времени назначена на контроль затяжки резьбы при сезонном обслуживании? Ожидалось direct/qa026. Получено: hybrid/qa026/confirm_switch; hybrid/qa026/confirm_switch; hybrid/qa026/confirm_switch
- d034 (прогоны 1, 2, 3): В каком порядке проверяют состояние гидрожидкости: проба, вода и загрязнение? Ожидалось direct/qa034. Получено: hybrid/qa034/confirm_switch; hybrid/qa034/confirm_switch; hybrid/qa034/confirm_switch
- d035 (прогоны 1, 2, 3): Какой сводный набор ограничений действует для гидромасла: нагрев, вода, грязь и класс чистоты? Ожидалось direct/qa035. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- d044 (прогоны 1, 2, 3): Разрешено ли уменьшить перечень обслуживания и какие виды работ всё равно обязательны? Ожидалось direct/qa044. Получено: hybrid/qa044/confirm_intent; hybrid/qa044/confirm_intent; hybrid/qa044/confirm_intent
- d047 (прогоны 1, 2, 3): Какую цель преследует регламентное обслуживание оборудования этой машины? Ожидалось direct/qa047. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e012 (прогоны 1, 2, 3): Проверяют ли проблесковый маяк после пуска двигателя? Ожидалось hybrid/qa011. Получено: direct/qa011/confirmed_wide; direct/qa011/confirmed_wide; direct/qa011/confirmed_wide
- e013 (прогоны 1, 2, 3): Как поступают с участками ржавчины, найденными после смены? Ожидалось hybrid/qa014. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e015 (прогоны 1, 2, 3): Какая предельная скорость ветра установлена для эксплуатации автолифта? Ожидалось hybrid/qa049. Получено: direct/qa049/confirmed; direct/qa049/confirmed; direct/qa049/confirmed
- n003 (прогоны 1, 2, 3): На каких оборотах должен вращаться насос, пока прогревается гидрожидкость? Ожидалось none/-. Получено: hybrid/qa013/confirm_scope; hybrid/qa013/confirm_scope; hybrid/qa013/confirm_scope
- n016 (прогоны 1, 2, 3): Сколько человек должно выполнять ТО-1? Ожидалось none/-. Получено: hybrid/qa007/within_hybrid; hybrid/qa007/within_hybrid; hybrid/qa007/within_hybrid
- n023 (прогоны 1, 2, 3): Обязательно ли счищать снег с автолифта перед выездом? Ожидалось hybrid/qa010. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- n025 (прогоны 1, 2, 3): Можно ли на время обслуживания положить ветошь на оборудование? Ожидалось hybrid/qa043. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- n026 (прогоны 1, 2, 3): Нужны ли перчатки при уборке фургона? Ожидалось hybrid/qa016. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- n028 (прогоны 1): По какому стандарту определено климатическое исполнение автолифта? Ожидалось hybrid/qa049. Получено: direct/qa049/confirmed_wide; hybrid/qa049/confirm_scope; hybrid/qa049/confirm_scope
- n029 (прогоны 1, 2, 3): Могут ли посторонние находиться рядом, пока автолифт обслуживают? Ожидалось hybrid/qa045. Получено: direct/qa045/confirmed_wide; direct/qa045/confirmed_wide; direct/qa045/confirmed_wide
