# Сводка прогонов DEV2

Вариант: v3, вопросов: 100, коммит: c498d84c623b88d69cd43ed3efbef8e11268bd1b
SHA-256 набора: cc059f6df439a8fc3bf2bbffe1eb40738656a942ea4709bf2cf850be14362f0a

- Прогон 1: верных 68 из 100 (direct 34 из 49, hybrid 8 из 21, none 26 из 30); ложных direct 0; none с вызовом модели 9; confirm_unavailable 0
- Прогон 2: верных 68 из 100 (direct 32 из 49, hybrid 8 из 21, none 28 из 30); ложных direct 0; none с вызовом модели 9; confirm_unavailable 0
- Прогон 3: верных 68 из 100 (direct 33 из 49, hybrid 7 из 21, none 28 из 30); ложных direct 0; none с вызовом модели 9; confirm_unavailable 0

Сумма верных: 204 из 300
Неустойчивых вопросов: 5 (d031, d042, n010, n015, n028)

## Неверные решения

- d002 (прогоны 1, 2, 3): Когда наступает очередное первое плановое обслуживание, если считать и месяцы, и часы гидросистемы? Ожидалось direct/qa002. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- d004 (прогоны 1, 2, 3): В какие два сезона года назначают сезонное обслуживание этой машины? Ожидалось direct/qa004. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d006 (прогоны 1, 2, 3): Какая зимняя и какая обычная нормы времени указаны для ежедневного обслуживания? Ожидалось direct/qa006. Получено: hybrid/qa006/confirm_intent; hybrid/qa006/confirm_intent; hybrid/qa006/confirm_intent
- d007 (прогоны 1, 2, 3): Какая полная норма времени указана для ТО-1 с разбивкой на собственные работы и ЕО? Ожидалось direct/qa007. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d008 (прогоны 1, 2, 3): Какая полная норма времени указана для СО с разбивкой на собственные работы и работы ТО-1? Ожидалось direct/qa008. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d009 (прогоны 1, 2, 3): Что именно входит в ежедневное обслуживание: подготовка, работы после смены и обработка фургона? Ожидалось direct/qa009. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d013 (прогоны 1, 2, 3): Сколько минимум должен работать насос без нагрузки, чтобы прогреть гидрожидкость? Ожидалось direct/qa013. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d015 (прогоны 1, 2, 3): Какая рекомендованная частота мойки фургона и в каком случае её проводят каждый день? Ожидалось direct/qa015. Получено: none/-/confirm_reject; none/-/confirm_reject; none/-/confirm_reject
- d016 (прогоны 1, 2, 3): Какие средства и принадлежности перечислены для санитарной уборки фургона? Ожидалось direct/qa016. Получено: hybrid/qa016/confirm_intent; hybrid/qa016/confirm_intent; hybrid/qa016/confirm_intent
- d025 (прогоны 1, 2, 3): Перечислите сезонные операции автолифта вместе с их нормами времени. Ожидалось direct/qa025. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d026 (прогоны 1, 2, 3): Какая норма времени назначена на контроль затяжки резьбы при сезонном обслуживании? Ожидалось direct/qa026. Получено: hybrid/qa026/confirm_switch; hybrid/qa026/confirm_switch; hybrid/qa026/confirm_switch
- d031 (прогоны 2, 3): Какие операции регламента имеют годовой срок выполнения? Ожидалось direct/qa031. Получено: direct/qa031/confirmed_wide; hybrid/qa031/confirm_scope; hybrid/qa031/confirm_intent
- d034 (прогоны 1, 2, 3): В каком порядке проверяют состояние гидрожидкости: проба, вода и загрязнение? Ожидалось direct/qa034. Получено: hybrid/qa034/confirm_switch; hybrid/qa034/confirm_switch; hybrid/qa034/confirm_switch
- d035 (прогоны 1, 2, 3): Какой сводный набор ограничений действует для гидромасла: нагрев, вода, грязь и класс чистоты? Ожидалось direct/qa035. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- d042 (прогоны 2): По какому документу выполняют замену гидрожидкости и что делать, если жидкость загрязнена и её нечем очистить? Ожидалось direct/qa042. Получено: direct/qa042/confirmed_wide; none/-/above_hybrid; direct/qa042/confirmed_wide
- d044 (прогоны 1, 2, 3): Разрешено ли уменьшить перечень обслуживания и какие виды работ всё равно обязательны? Ожидалось direct/qa044. Получено: hybrid/qa044/confirm_intent; hybrid/qa044/confirm_intent; hybrid/qa044/confirm_intent
- d047 (прогоны 1, 2, 3): Какую цель преследует регламентное обслуживание оборудования этой машины? Ожидалось direct/qa047. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- d049 (прогоны 1, 2, 3): Из полного перечня подготовки к выезду нужна только проверка исправности шин. Ожидалось hybrid/qa010. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e011 (прогоны 1, 2, 3): Нужно ли перед выездом проверять тормозную жидкость? Ожидалось hybrid/qa010. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e012 (прогоны 1, 2, 3): Проверяют ли проблесковый маяк после пуска двигателя? Ожидалось hybrid/qa011. Получено: direct/qa011/confirmed_wide; direct/qa011/confirmed_wide; direct/qa011/confirmed_wide
- e013 (прогоны 1, 2, 3): Как поступают с участками ржавчины, найденными после смены? Ожидалось hybrid/qa014. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e014 (прогоны 1, 2, 3): Допускается ли смазывать двигатель, пока он работает? Ожидалось hybrid/qa043. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- e015 (прогоны 1, 2, 3): Какая предельная скорость ветра установлена для эксплуатации автолифта? Ожидалось hybrid/qa049. Получено: direct/qa049/confirmed; direct/qa049/confirmed; direct/qa049/confirmed
- e016 (прогоны 1, 2, 3): Какие требования к освещению помещения, где обслуживают автолифт? Ожидалось hybrid/qa046. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- n006 (прогоны 1, 2, 3): Сколько минут держат фильтроэлемент в ультразвуковой ванне? Ожидалось none/-. Получено: hybrid/qa022/confirm_reject; hybrid/qa022/confirm_reject; hybrid/qa022/confirm_reject
- n010 (прогоны 1): Какая норма времени дана на снятие и осмотр пальцев крепления гидроцилиндров? Ожидалось none/-. Получено: hybrid/qa032/confirm_scope; none/-/confirm_reject; none/-/confirm_reject
- n015 (прогоны 1): При какой влажности воздуха допускается эксплуатировать автолифт? Ожидалось none/-. Получено: hybrid/qa049/confirm_scope; none/-/confirm_reject; none/-/confirm_reject
- n016 (прогоны 1, 2, 3): Сколько человек должно выполнять ТО-1? Ожидалось none/-. Получено: hybrid/qa007/within_hybrid; hybrid/qa007/within_hybrid; hybrid/qa007/within_hybrid
- n023 (прогоны 1, 2, 3): Обязательно ли счищать снег с автолифта перед выездом? Ожидалось hybrid/qa010. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- n024 (прогоны 1, 2, 3): Надо ли по окончании смены проверять, как закреплены аккумуляторы? Ожидалось hybrid/qa014. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- n025 (прогоны 1, 2, 3): Можно ли на время обслуживания положить ветошь на оборудование? Ожидалось hybrid/qa043. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
- n026 (прогоны 1, 2, 3): Нужны ли перчатки при уборке фургона? Ожидалось hybrid/qa016. Получено: none/-/confirm_other; none/-/confirm_other; none/-/confirm_other
- n028 (прогоны 3): По какому стандарту определено климатическое исполнение автолифта? Ожидалось hybrid/qa049. Получено: hybrid/qa049/confirm_scope; hybrid/qa049/confirm_scope; direct/qa049/confirmed_wide
- n029 (прогоны 1, 2, 3): Могут ли посторонние находиться рядом, пока автолифт обслуживают? Ожидалось hybrid/qa045. Получено: direct/qa045/confirmed_wide; direct/qa045/confirmed_wide; direct/qa045/confirmed_wide
- n030 (прогоны 1, 2, 3): Какое покрытие должно быть на перроне, где работает автолифт? Ожидалось hybrid/qa050. Получено: none/-/above_hybrid; none/-/above_hybrid; none/-/above_hybrid
