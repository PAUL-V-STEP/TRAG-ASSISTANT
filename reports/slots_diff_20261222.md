# Сверка слотов 2026-12-22

Третье состояние — `LEMMA_RULES_VERSION=2` (5.6 п. 8.1–8.4 и 8.6).
H1 и H2 включены только для контроля. Правила 5.6 п. 8 и глоссарий по ним не подбирались.

Вопросов: 294.
glossary_canonical: 5038baecb272359c4574dc6fabba2593a322bc50d99641fe366f6febe1329ba9
glossary_extra: c9025a06b2a1207826450f297bf44f63d0c82df7f67a253a892b31bc763e6ddf
glossary_sha256: 9304b8b285120587891ec5766699ca36c58885d99512d39e29853c092b44d126
Подтверждений слотов: 0.
SHA-256 файла подтверждений: файла нет.

Аббревиатуры: АКБ, АЛ, ВС, ГОСТ, ЕО, КОМ, МОП, СО, ТО, ТО-1

## `t001` (qa_tests)

Вопрос: Сколько всего видов ТО у автолифта и какие?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t002` (qa_tests)

Вопрос: Через какое время после предыдущего делают ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t003` (qa_tests)

Вопрос: Через сколько часов наработки гидравлики положено ТО1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t004` (qa_tests)

Вопрос: Весной и осенью какое обслуживание проводят?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t005` (qa_tests)

Вопрос: Сколько минут отводится на ежедневный осмотр автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `t006` (qa_tests)

Вопрос: Сколько длится ежесменное обслуживание зимой?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t007` (qa_tests)

Вопрос: Сколько по времени занимает техобслуживание № 1 целиком?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t008` (qa_tests)

Вопрос: Какая норма времени на весеннее обслуживание автолифта?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t009` (qa_tests)

Вопрос: Из каких частей состоит ежедневное обслуживание?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t010` (qa_tests)

Вопрос: Какие уровни жидкостей проверить перед выездом на перрон?

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t011` (qa_tests)

Вопрос: Что проверить, когда завели двигатель, при ежедневном осмотре?

- без лемм: maintenance_level=-, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `t012` (qa_tests)

Вопрос: Как подготовить гидравлику к работе в мороз?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t013` (qa_tests)

Вопрос: Сколько времени должна крутиться гидравлика без нагрузки зимой, прежде чем начинать работу?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t014` (qa_tests)

Вопрос: Что делать с машиной в конце рабочего дня?

- без лемм: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=после окончания работы, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `t015` (qa_tests)

Вопрос: Сколько раз в неделю нужна санобработка кузова-фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t016` (qa_tests)

Вопрос: Какой инвентарь нужен для дезинфекции фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t017` (qa_tests)

Вопрос: Сколько миллилитров Унидема на ведро в 10 литров?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t018` (qa_tests)

Вопрос: Можно ли мыть фургон холодной водой и какая температура нужна?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t019` (qa_tests)

Вопрос: Что мыть сначала — потолок или пол фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t020` (qa_tests)

Вопрос: После мойки фургона раствор нужно смывать водой?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t021` (qa_tests)

Вопрос: Перечень работ при техобслуживании № 1?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t022` (qa_tests)

Вопрос: Сколько часов уходит на промывку фильтра гидравлики в ультразвуковой ванне?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=фильтроэлемент
- Без лемм → версия 2: верно. добавлен слот part=фильтроэлемент

## `t023` (qa_tests)

Вопрос: Сколько времени на шприцевание тавотниц при ТО-1?

- без лемм: maintenance_level=ТО-1, node=подъемный механизм, part=-, operation=шприцевание пресс-масленок, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=подъемный механизм, part=пресс-масленка, operation=шприцевание пресс-масленок, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=подъемный механизм, part=пресс-масленка, operation=шприцевание пресс-масленок, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=пресс-масленка
- Без лемм → версия 2: верно. добавлен слот part=пресс-масленка

## `t024` (qa_tests)

Вопрос: Сколько часов на чистку аккумуляторов от электролита при ТО-1?

- без лемм: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t025` (qa_tests)

Вопрос: Что входит в осеннее обслуживание автолифта?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t026` (qa_tests)

Вопрос: Сколько времени на подтяжку резьбовых соединений при сезонном обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- Без лемм → леммы: верно. уровень обслуживания стал СО; добавлен слот operation=проверка затяжки резьбовых соединений
- Без лемм → версия 2: верно. уровень обслуживания стал СО; добавлен слот operation=проверка затяжки резьбовых соединений

## `t027` (qa_tests)

Вопрос: Сколько по времени осмотр подшипников роликов ножничного механизма?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=подъемный механизм; добавлен слот operation=осмотр подшипников роликов стрелы пантографа
- Без лемм → версия 2: верно. добавлен слот node=подъемный механизм; добавлен слот operation=осмотр подшипников роликов стрелы пантографа

## `t028` (qa_tests)

Вопрос: Норма времени на осмотр роликов выдвижной платформы при СО?

- без лемм: maintenance_level=СО, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=площадки, part=-, operation=осмотр роликов площадок, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=площадки, part=-, operation=осмотр роликов площадок, condition=-, period=-
- Без лемм → леммы: верно. снят слот part=рабочая платформа; добавлен слот operation=осмотр роликов площадок
- Без лемм → версия 2: верно. снят слот part=рабочая платформа; добавлен слот operation=осмотр роликов площадок

## `t029` (qa_tests)

Вопрос: Сколько часов на восстановление лакокрасочного покрытия при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t030` (qa_tests)

Вопрос: Что проверить осенью у отопления и обдува стекла и сколько это займет?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t031` (qa_tests)

Вопрос: Какие ежегодные работы предусмотрены для автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t032` (qa_tests)

Вопрос: Как часто снимать пальцы крепления цилиндров пантографа?

- без лемм: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=гидроцилиндр, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=гидроцилиндр, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=гидроцилиндр
- Без лемм → версия 2: верно. добавлен слот part=гидроцилиндр

## `t033` (qa_tests)

Вопрос: С какой периодичностью проводится ежегодная проверка технического состояния?

- без лемм: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=1 год
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=техническое освидетельствование, condition=-, period=1 год
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=1 год
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `t034` (qa_tests)

Вопрос: Как взять пробу и проверить гидромасло?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t035` (qa_tests)

Вопрос: Какие предельные показатели для гидромасла указаны в документе?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t036` (qa_tests)

Вопрос: Выше скольки градусов нельзя нагревать гидравлику?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t037` (qa_tests)

Вопрос: Сколько процентов воды допустимо в гидромасле?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t038` (qa_tests)

Вопрос: Какой процент загрязнений допустим для рабочей жидкости?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t039` (qa_tests)

Вопрос: Какой класс чистоты гидромасла нужен по ГОСТ 17216-71?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t040` (qa_tests)

Вопрос: Почему на промокательной бумаге черное пятно от гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t041` (qa_tests)

Вопрос: Масло на смотровом стекле ниже метки — можно ли работать?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=мерное стекло, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=мерное стекло, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=гидросистема; добавлен слот part=мерное стекло
- Без лемм → версия 2: верно. добавлен слот node=гидросистема; добавлен слот part=мерное стекло

## `t042` (qa_tests)

Вопрос: Как поменять масло в гидравлике автолифта?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t043` (qa_tests)

Вопрос: Можно ли подтягивать соединения гидросистемы под давлением?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t044` (qa_tests)

Вопрос: Можно ли пропустить смазочные работы при ТО, если нет времени?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t045` (qa_tests)

Вопрос: Может ли водитель без зачета по эксплуатации обслуживать автолифт?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t046` (qa_tests)

Вопрос: В каком журнале отмечают проведенное ТО?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t047` (qa_tests)

Вопрос: Зачем вообще нужна профилактика автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t048` (qa_tests)

Вопрос: Где найти порядок обслуживания Mercedes Atego?

- без лемм: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `t049` (qa_tests)

Вопрос: Можно ли работать на автолифте при ветре 25 м/с?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `t050` (qa_tests)

Вопрос: Можно ли выезжать на автолифте на городские дороги?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c01a` (qa_tests)

Вопрос: Как часто делают ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c01b` (qa_tests)

Вопрос: Как часто делают СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c02a` (qa_tests)

Вопрос: Сколько длится ЕО?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c02b` (qa_tests)

Вопрос: Сколько длится ЕО зимой?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c03a` (qa_tests)

Вопрос: Трудоемкость ТО-1 в часах?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c03b` (qa_tests)

Вопрос: Трудоемкость СО в часах?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c04a` (qa_tests)

Вопрос: Сколько воды допускается в гидрожидкости в процентах?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c04b` (qa_tests)

Вопрос: Сколько загрязнений допускается в гидрожидкости в процентах?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c05a` (qa_tests)

Вопрос: Что делать с автолифтом перед выездом?

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `c05b` (qa_tests)

Вопрос: Что делать с автолифтом после окончания работы?

- без лемм: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=после окончания работы, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `c06a` (qa_tests)

Вопрос: Какие работы выполняют при ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c06b` (qa_tests)

Вопрос: Какие работы выполняют при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c07a` (qa_tests)

Вопрос: Что нужно делать раз в год?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c07b` (qa_tests)

Вопрос: Что нужно делать раз в три года?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=3 год
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=3 год
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=3 год
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c08a` (qa_tests)

Вопрос: Как часто санобработка фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c08b` (qa_tests)

Вопрос: В каком порядке санобработка фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c09a` (qa_tests)

Вопрос: Сколько моющего средства на 10 л воды?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=фургон; добавлен слот part=Магос Унидем
- Без лемм → версия 2: верно. добавлен слот node=фургон; добавлен слот part=Магос Унидем

## `c09b` (qa_tests)

Вопрос: Какой температуры воду брать для мойки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c10a` (qa_tests)

Вопрос: Сколько времени осмотр роликов стрелы пантографа?

- без лемм: maintenance_level=-, node=подъемный механизм, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=стрела пантографа, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=стрела пантографа, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=стрела пантографа
- Без лемм → версия 2: верно. добавлен слот part=стрела пантографа

## `c10b` (qa_tests)

Вопрос: Сколько времени осмотр роликов выдвижной площадки?

- без лемм: maintenance_level=-, node=площадки, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=площадки, part=-, operation=осмотр роликов площадок, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=площадки, part=-, operation=осмотр роликов площадок, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=осмотр роликов площадок
- Без лемм → версия 2: верно. добавлен слот operation=осмотр роликов площадок

## `c11a` (qa_tests)

Вопрос: Какая максимальная температура гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c11b` (qa_tests)

Вопрос: Какая максимальная температура воздуха для работы автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c12a` (qa_tests)

Вопрос: Сколько часов промывка фильтроэлемента при ТО-1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c12b` (qa_tests)

Вопрос: Сколько часов обслуживание аккумуляторов при ТО-1?

- без лемм: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c13a` (qa_tests)

Вопрос: Сколько часов должна отработать гидравлика до ТО-1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `c13b` (qa_tests)

Вопрос: Сколько часов уходит на выполнение ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n01` (qa_tests)

Вопрос: Какую марку гидравлического масла заливать в бак и сколько литров нужно для полной замены?

- без лемм: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n02` (qa_tests)

Вопрос: Какое рабочее давление в гидросистеме автолифта в МПа?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n03` (qa_tests)

Вопрос: Какой момент затяжки резьбовых соединений рамы?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=проверка затяжки резьбовых соединений
- Без лемм → версия 2: верно. добавлен слот operation=проверка затяжки резьбовых соединений

## `n04` (qa_tests)

Вопрос: Когда проводится ТО-2 автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n05` (qa_tests)

Вопрос: Какой объем бака гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=бак гидросистемы
- Без лемм → версия 2: верно. добавлен слот part=бак гидросистемы

## `n06` (qa_tests)

Вопрос: Какая грузоподъемность автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n07` (qa_tests)

Вопрос: На какую высоту поднимается кузов автолифта?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n08` (qa_tests)

Вопрос: Какое давление должно быть в шинах автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n09` (qa_tests)

Вопрос: Как часто менять масло в двигателе шасси?

- без лемм: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n10` (qa_tests)

Вопрос: Как устранить течь гидроцилиндра?

- без лемм: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n11` (qa_tests)

Вопрос: Каким средством обрабатывать кабину водителя?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `n12` (qa_tests)

Вопрос: Какой каталожный номер у фильтроэлемента гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg1` (qa_tests)

Вопрос: А трудоемкость у него какая?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg2` (qa_tests)

Вопрос: А как её проверить на загрязнение?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=проверка гидрожидкости на загрязнение, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg3` (qa_tests)

Вопрос: А в каком порядке её делать?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg4` (qa_tests)

Вопрос: А какая у него трудоемкость?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg5` (qa_tests)

Вопрос: Не меньше скольки минут?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `dg6` (qa_tests)

Вопрос: А зимой?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d001` (DEV)

Вопрос: Какие три вида обслуживания названы для этой машины и чем они различаются по сроку?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d002` (DEV)

Вопрос: Когда наступает очередное первое плановое обслуживание, если считать и месяцы, и часы гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `d003` (DEV)

Вопрос: Если ориентироваться только на часы работы гидравлики, какое значение служит порогом для ТО-1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d004` (DEV)

Вопрос: В какие два сезона года назначают сезонное обслуживание этой машины?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d005` (DEV)

Вопрос: Сколько минут занимает ежедневное обслуживание, если зимняя норма не применяется?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d006` (DEV)

Вопрос: Какая зимняя и какая обычная нормы времени указаны для ежедневного обслуживания?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `d007` (DEV)

Вопрос: Какая полная норма времени указана для ТО-1 с разбивкой на собственные работы и ЕО?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `d008` (DEV)

Вопрос: Какая полная норма времени указана для СО с разбивкой на собственные работы и работы ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d009` (DEV)

Вопрос: Что именно входит в ежедневное обслуживание: подготовка, работы после смены и обработка фургона?

- без лемм: maintenance_level=ЕО, node=фургон, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=фургон, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=фургон, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d010` (DEV)

Вопрос: Какой полный перечень проверок выполняют, готовя автолифт к выезду?

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d011` (DEV)

Вопрос: После пуска мотора какие механизмы, приборы и отсутствие течи входят в ежедневную проверку?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `d012` (DEV)

Вопрос: Как прогревают рабочую жидкость гидросистемы, если температура воздуха отрицательная?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=прогрев рабочей жидкости, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=гидрожидкость
- Без лемм → версия 2: верно. добавлен слот part=гидрожидкость

## `d013` (DEV)

Вопрос: Сколько минимум должен работать насос без нагрузки, чтобы прогреть гидрожидкость?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d014` (DEV)

Вопрос: Что делают с машиной, когда смена уже закончена: очистка, коррозия, проводка и батареи?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `d015` (DEV)

Вопрос: Какая рекомендованная частота мойки фургона и в каком случае её проводят каждый день?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d016` (DEV)

Вопрос: Какие средства и принадлежности перечислены для санитарной уборки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `d017` (DEV)

Вопрос: Сколько миллилитров Магос Унидем добавляют на десять литров тёплой воды?

- без лемм: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d018` (DEV)

Вопрос: Какая температура чистой воды указана для ведра при уборке фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d019` (DEV)

Вопрос: В какой последовательности выполняют санитарную уборку внутри фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `d020` (DEV)

Вопрос: Следует ли смывать моющий раствор со стен фургона после обработки?

- без лемм: maintenance_level=СО, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. снят ложный уровень обслуживания

## `d021` (DEV)

Вопрос: Какой полный перечень работ выполняют при техническом обслуживании номер один?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d022` (DEV)

Вопрос: Как обслуживают фильтроэлемент гидросистемы при ТО-1 и сколько часов это занимает?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d023` (DEV)

Вопрос: Сколько часов заложено на прошприцовку пресс-масленок и смазку направляющих подъёмника?

- без лемм: maintenance_level=-, node=-, part=пресс-масленка, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=пресс-масленка, operation=прошприцевать, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=пресс-масленка, operation=прошприцевать, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=прошприцевать
- Без лемм → версия 2: верно. добавлен слот operation=прошприцевать

## `d024` (DEV)

Вопрос: Какая норма времени указана для обслуживания аккумуляторных батарей при ТО-1?

- без лемм: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d025` (DEV)

Вопрос: Перечислите сезонные операции автолифта вместе с их нормами времени.

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. уровень обслуживания стал СО
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `d026` (DEV)

Вопрос: Какая норма времени назначена на контроль затяжки резьбы при сезонном обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. уровень обслуживания стал СО
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `d027` (DEV)

Вопрос: Что осматривают у роликов стрелы пантографа при СО и сколько это занимает?

- без лемм: maintenance_level=СО, node=подъемный механизм, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=подъемный механизм, part=стрела пантографа, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=подъемный механизм, part=стрела пантографа, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=стрела пантографа
- Без лемм → версия 2: верно. добавлен слот part=стрела пантографа

## `d028` (DEV)

Вопрос: Что осматривают на передвижной и выдвижной площадках при СО и какая норма времени?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=площадки, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=площадки, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=площадки
- Без лемм → версия 2: верно. добавлен слот node=площадки

## `d029` (DEV)

Вопрос: Что делают с окраской оборудования при СО и сколько времени на это отведено?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=восстановление лакокрасочного покрытия
- Без лемм → версия 2: верно. добавлен слот operation=восстановление лакокрасочного покрытия

## `d030` (DEV)

Вопрос: Что проверяют в электрооборудовании при СО, в том числе осенью, и какая норма времени?

- без лемм: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d031` (DEV)

Вопрос: Какие операции регламента имеют годовой срок выполнения?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d032` (DEV)

Вопрос: Какой многолетний срок установлен для снятия пальцев цилиндров подъёмника?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=подъемный механизм; добавлен слот operation=осмотр пальцев крепления гидроцилиндров
- Без лемм → версия 2: верно. добавлен слот node=подъемный механизм; добавлен слот operation=осмотр пальцев крепления гидроцилиндров

## `d033` (DEV)

Вопрос: Как часто проводят техническое освидетельствование и указана ли его трудоёмкость?

- без лемм: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d034` (DEV)

Вопрос: В каком порядке проверяют состояние гидрожидкости: проба, вода и загрязнение?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d035` (DEV)

Вопрос: Какой сводный набор ограничений действует для гидромасла: нагрев, вода, грязь и класс чистоты?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d036` (DEV)

Вопрос: Выше какой температуры не должна подниматься рабочая температура гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d037` (DEV)

Вопрос: Какая наибольшая доля воды допускается в гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d038` (DEV)

Вопрос: До какой доли массы допускается загрязнение гидромасла?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d039` (DEV)

Вопрос: Какой класс чистоты по ГОСТ требуется для гидрожидкости поршневых насосов?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d040` (DEV)

Вопрос: Как по пятну на промокательной бумаге понять, что гидрожидкость загрязнена?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d041` (DEV)

Вопрос: Можно ли эксплуатировать автолифт, если масло в баке ниже нижней метки мерного стекла?

- без лемм: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d042` (DEV)

Вопрос: По какому документу выполняют замену гидрожидкости и что делать, если жидкость загрязнена и её нечем очистить?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d043` (DEV)

Вопрос: Какие действия запрещены при техническом обслуживании автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d044` (DEV)

Вопрос: Разрешено ли уменьшить перечень обслуживания и какие виды работ всё равно обязательны?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d045` (DEV)

Вопрос: Кого допускают к обслуживанию автолифта и можно ли при этом присутствовать посторонним?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=КОМ, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=КОМ
- Без лемм → версия 2: верно. слоты не изменились

## `d046` (DEV)

Вопрос: В каком помещении проводят обслуживание и где фиксируют его выполнение?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d047` (DEV)

Вопрос: Какую цель преследует регламентное обслуживание оборудования этой машины?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d048` (DEV)

Вопрос: По какому руководству обслуживают шасси Мерседес Бенц ATEGO 1518?

- без лемм: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d049` (DEV)

Вопрос: Из полного перечня подготовки к выезду нужна только проверка исправности шин.

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `d050` (DEV)

Вопрос: Сообщена ли в руководстве норма времени на техническое освидетельствование?

- без лемм: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h001` (H1)

Вопрос: Какие категории технического обслуживания предусмотрены для этого автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h002` (H1)

Вопрос: Какой промежуток времени допускается между плановыми ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h003` (H1)

Вопрос: При какой наработке гидравлики наступает ТО-1, если не учитывать два месяца?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=2 месяц
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=2 месяц
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=2 месяц
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h004` (H1)

Вопрос: В какие сезоны выполняют сезонное обслуживание автолифта?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h005` (H1)

Вопрос: Какая длительность обычного ежедневного обслуживания без зимней поправки?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h006` (H1)

Вопрос: Какая норма времени для ЕО в холодный сезон?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h007` (H1)

Вопрос: Какое время занимает полный комплекс ТО-1 вместе с ежедневными операциями?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h008` (H1)

Вопрос: Какое время требуется для сезонного ТО с учётом работ ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h009` (H1)

Вопрос: Что выполняют при ежедневном обслуживании до рейса и после него?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h010` (H1)

Вопрос: Что необходимо контролировать перед отправкой автолифта на перрон?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h011` (H1)

Вопрос: Что контролируют после запуска мотора при ежедневном обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h012` (H1)

Вопрос: Как поступить с гидрожидкостью при отрицательной температуре перед эксплуатацией?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=СО, node=гидросистема, part=гидрожидкость, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=зима, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h013` (H1)

Вопрос: Какой минимум времени насос работает без нагрузки для прогрева жидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h014` (H1)

Вопрос: Какие действия завершают ежедневное обслуживание после работы?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=после окончания работы, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=после окончания работы, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=после окончания работы, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h015` (H1)

Вопрос: Как определяется необходимость санитарной обработки фургона по неделям?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `h016` (H1)

Вопрос: Какие принадлежности и температура воды нужны для санитарной обработки кузова?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `h017` (H1)

Вопрос: Какое количество Магос Унидем требуется на ведро с 10 л теплой воды?

- без лемм: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h018` (H1)

Вопрос: До какой температуры допускается нагрев чистой воды для уборки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h019` (H1)

Вопрос: Как последовательно выполнять санитарную уборку от удаления мусора до обработки пола?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=фургон; добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот node=фургон; добавлен слот operation=санитарная обработка

## `h020` (H1)

Вопрос: Требуется ли вытирать или ополаскивать поверхность после обработки моющим раствором?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h021` (H1)

Вопрос: Какие операции выполняют при первом плановом техническом обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `h022` (H1)

Вопрос: Какова норма времени на промывку фильтроэлемента гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h023` (H1)

Вопрос: Какова норма времени на смазку шарниров и направляющих при ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h024` (H1)

Вопрос: Сколько времени предусмотрено на профилактику аккумуляторных батарей при ТО-1?

- без лемм: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h025` (H1)

Вопрос: Какие работы и нормы времени входят в сезонное обслуживание?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h026` (H1)

Вопрос: Сколько времени отведено на проверку резьбовых соединений при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h027` (H1)

Вопрос: Какова трудоёмкость проверки подшипников роликов пантографа при сезонном ТО?

- без лемм: maintenance_level=-, node=подъемный механизм, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=осмотр подшипников роликов стрелы пантографа
- Без лемм → версия 2: верно. уровень обслуживания стал СО; добавлен слот operation=осмотр подшипников роликов стрелы пантографа

## `h028` (H1)

Вопрос: Какая трудоёмкость у сезонного осмотра роликовых дорожек выдвижной площадки?

- без лемм: maintenance_level=-, node=площадки, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=площадки, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=площадки, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `h029` (H1)

Вопрос: Какова норма времени на восстановление повреждённой окраски при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h030` (H1)

Вопрос: Сколько времени отведено на обслуживание электроагрегатов и осеннюю проверку отопления?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `h031` (H1)

Вопрос: Какие операции выполняются в рамках СО с годовым интервалом?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h032` (H1)

Вопрос: Когда необходимо демонтировать и осмотреть пальцы крепления гидроцилиндров?

- без лемм: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h033` (H1)

Вопрос: Какой интервал установлен для технического освидетельствования автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h034` (H1)

Вопрос: Как отобрать пробу гидрожидкости и определить наличие воды и загрязнений?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h035` (H1)

Вопрос: Какие пределы температуры, воды, загрязнений и класса чистоты установлены для гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h036` (H1)

Вопрос: Какой верхний температурный предел рабочей жидкости гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=гидрожидкость
- Без лемм → версия 2: верно. добавлен слот part=гидрожидкость

## `h037` (H1)

Вопрос: Какое содержание воды в гидрожидкости считается предельно допустимым?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- Без лемм → леммы: ложно. снят слот node=гидросистема; снят слот part=гидрожидкость, хотя текст вопроса его называет; снят слот operation=проверка гидрожидкости на воду
- Без лемм → версия 2: верно. слоты не изменились

## `h038` (H1)

Вопрос: Какой предел массы загрязнений установлен для гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h039` (H1)

Вопрос: Какому классу по ГОСТ 17216-71 должна соответствовать жидкость для поршневых насосов?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=гидросистема; добавлен слот part=гидравлическая насосная установка
- Без лемм → версия 2: верно. добавлен слот node=гидросистема; добавлен слот part=гидравлическая насосная установка

## `h040` (H1)

Вопрос: Как по результатам фильтрования через промокательную бумагу распознать загрязнение?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h041` (H1)

Вопрос: Какую марку моторного масла следует использовать в двигателе шасси?

- без лемм: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h042` (H1)

Вопрос: Какой момент затяжки требуется для болтов колёс?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h043` (H1)

Вопрос: Какое давление масла должно быть в двигателе?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h044` (H1)

Вопрос: Какое давление воздуха нужно поддерживать в шинах?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h045` (H1)

Вопрос: Какой каталожный номер имеет уплотнение гидроцилиндра?

- без лемм: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидроцилиндр, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h046` (H1)

Вопрос: Какая ёмкость установленных аккумуляторных батарей?

- без лемм: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h047` (H1)

Вопрос: Какова максимальная грузоподъёмность рабочей платформы?

- без лемм: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h048` (H1)

Вопрос: Какая модель гидравлического насоса установлена на автолифте?

- без лемм: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h049` (H1)

Вопрос: Какой расход топлива у автолифта на 100 км?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h050` (H1)

Вопрос: Какие операции выполняются при ТО-2?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-01` (H2)

Вопрос: Какие регламентные виды обслуживания назначены автолифту и с каким сроком каждый из них связан?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h2-02` (H2)

Вопрос: Каким календарным сроком или наработкой гидросистемы ограничено очередное ТО-1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-03` (H2)

Вопрос: Сколько раз за календарный год и в какие сезоны назначают сезонное обслуживание?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-04` (H2)

Вопрос: Какая норма времени действует для ежедневного обслуживания вне зимнего периода?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h2-05` (H2)

Вопрос: Как зимой меняется норма времени ежедневного обслуживания и какая она в остальное время?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=зима, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h2-06` (H2)

Вопрос: Из каких частей складывается полная норма времени ТО-1 вместе с ежедневными работами?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-07` (H2)

Вопрос: Из чего складывается полная норма времени сезонного обслуживания?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. уровень обслуживания стал СО
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `h2-08` (H2)

Вопрос: Какие две основные части ежедневного обслуживания названы в руководстве и какая обработка фургона к нему относится?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=фургон, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=фургон, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h2-09` (H2)

Вопрос: Какие уровни, запас топлива, состояние шин и наружную очистку проверяют перед выездом?

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-10` (H2)

Вопрос: Какие узлы и системы проверяют уже после пуска двигателя при ежедневном обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `h2-11` (H2)

Вопрос: Что сделать с насосом гидросистемы при морозе, прежде чем давать гидравлике нагрузку?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=СО, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=-, condition=зима, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания; добавлен слот part=гидравлическая насосная установка
- Без лемм → версия 2: верно. добавлен слот part=гидравлическая насосная установка

## `h2-12` (H2)

Вопрос: Каков нижний предел холостой работы насоса при прогреве рабочей жидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-13` (H2)

Вопрос: Какие работы закрывают смену после возвращения автолифта с линии?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h2-14` (H2)

Вопрос: От чего зависит частота мойки фургона и какая частота рекомендована при обычном и сильном загрязнении?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=сильное загрязнение, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=сильное загрязнение, period=-
- Без лемм → леммы: верно. добавлен слот condition=сильное загрязнение
- Без лемм → версия 2: верно. добавлен слот condition=сильное загрязнение

## `h2-15` (H2)

Вопрос: Какой инвентарь и какой диапазон температуры воды указаны для уборки внутри фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-16` (H2)

Вопрос: В какой пропорции готовят раствор Магос Унидем для мойки фургона?

- без лемм: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-17` (H2)

Вопрос: В каком диапазоне держат температуру чистой воды для мойки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-18` (H2)

Вопрос: С какого действия начинают уборку фургона и в каком порядке затем моют поверхности?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h2-19` (H2)

Вопрос: Нужно ли после моющего раствора ополаскивать или протирать обработанные поверхности фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-20` (H2)

Вопрос: Какие блоки работ выполняют при ТО-1, включая ежедневное обслуживание, фильтр, смазку и батареи?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `h2-21` (H2)

Вопрос: Для операции с фильтроэлементом укажите лишь длительность, без порядка работ.

- без лемм: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: ложно. остался или появился ложный уровень обслуживания
- Без лемм → версия 2: верно. слоты не изменились

## `h2-22` (H2)

Вопрос: Что смазывают при ТО-1 и какая норма времени на эту смазку?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-23` (H2)

Вопрос: Что делают с аккумуляторными батареями при ТО-1 и сколько времени на это отведено?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=электрооборудование
- Без лемм → версия 2: верно. добавлен слот node=электрооборудование

## `h2-24` (H2)

Вопрос: Какие собственные работы сезонного обслуживания перечислены вместе с их нормами времени?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. уровень обслуживания стал СО
- Без лемм → версия 2: верно. уровень обслуживания стал СО

## `h2-25` (H2)

Вопрос: Через сколько лет положено снимать пальцы цилиндров подъёмника для осмотра?

- без лемм: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-26` (H2)

Вопрос: Какой верхний предел рабочей температуры установлен для гидрожидкости автолифта?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-27` (H2)

Вопрос: При каком уровне масла и при каком положении опор и кузова эксплуатация автолифта запрещена?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слот node: фургон → гидросистема
- Без лемм → версия 2: верно. слот node: фургон → гидросистема

## `h2-28` (H2)

Вопрос: Какое условие допуска персонала к обслуживанию и что сказано о присутствии посторонних?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-29` (H2)

Вопрос: В каком диапазоне температуры воздуха и при каком ветре допускается работа автолифта?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-30` (H2)

Вопрос: Где разрешена работа автолифта и предусмотрен ли его выезд на дороги общего пользования?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-31` (H2)

Вопрос: Из перечня подготовки к выезду назовите только проверку уровня тормозной жидкости.

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-32` (H2)

Вопрос: Что проверяют до выезда и что проверяют уже после пуска двигателя?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-33` (H2)

Вопрос: Сколько часов занимают собственные работы ТО-1, если ежедневное обслуживание не учитывать?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `h2-34` (H2)

Вопрос: С какой периодичностью проводят ТО-1 и сезонное обслуживание?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. уровень обслуживания стал ТО-1

## `h2-35` (H2)

Вопрос: Какие ограничения действуют для гидрожидкости по температуре нагрева и по уровню масла в баке?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-36` (H2)

Вопрос: Нужно ли при уборке фургона мыть пол раньше потолка?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-37` (H2)

Вопрос: Как часто моют фургон и сколько моющего средства кладут в раствор?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=Магос Унидем, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=Магос Унидем
- Без лемм → версия 2: верно. добавлен слот part=Магос Унидем

## `h2-38` (H2)

Вопрос: Разрешено ли при обслуживании поднимать рабочую платформу под линиями электропередачи?

- без лемм: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=площадки, part=рабочая платформа, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-39` (H2)

Вопрос: Какие работы входят в сезонное обслуживание и как часто снимают пальцы гидроцилиндров?

- без лемм: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр пальцев крепления гидроцилиндров, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-40` (H2)

Вопрос: Какой предел содержания воды указан для гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=проверка гидрожидкости на воду
- Без лемм → версия 2: верно. добавлен слот operation=проверка гидрожидкости на воду

## `h2-41` (H2)

Вопрос: Какая вязкость рекомендована для гидрожидкости автолифта?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-42` (H2)

Вопрос: Какова снаряжённая масса автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-43` (H2)

Вопрос: Сколько пресс-масленок установлено на подъёмном механизме?

- без лемм: maintenance_level=-, node=-, part=пресс-масленка, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=пресс-масленка, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=пресс-масленка, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=подъемный механизм
- Без лемм → версия 2: верно. добавлен слот node=подъемный механизм

## `h2-44` (H2)

Вопрос: Какой цвет должен иметь лакокрасочное покрытие оборудования?

- без лемм: maintenance_level=-, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-45` (H2)

Вопрос: Где на баке расположен сливной кран для отбора пробы гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-46` (H2)

Вопрос: Какой срок службы аккумуляторных батарей указан в руководстве по обслуживанию?

- без лемм: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-47` (H2)

Вопрос: Какова длина телескопической ручки флаундера?

- без лемм: maintenance_level=-, node=-, part=флаундер, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=флаундер, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=флаундер, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-48` (H2)

Вопрос: Сколько литров антифриза вмещает расширительный бачок?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-49` (H2)

Вопрос: Через какой срок фильтроэлемент гидросистемы подлежит замене, если его не промывать?

- без лемм: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `h2-50` (H2)

Вопрос: Какова паспортная высота подъёма кузова автолифта?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa001` (qa_base)

Вопрос: Какие виды технического обслуживания предусмотрены для автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa002` (qa_base)

Вопрос: Как часто проводится техническое обслуживание № 1 (ТО-1) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa003` (qa_base)

Вопрос: Через сколько часов работы гидросистемы проводится ТО-1 автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa004` (qa_base)

Вопрос: Как часто проводится сезонное техническое обслуживание (СО) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa005` (qa_base)

Вопрос: Какова трудоемкость ежедневного технического обслуживания (ЕО) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa006` (qa_base)

Вопрос: Какова трудоемкость ЕО автолифта АЛ 3У-М6 зимой?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=зима, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa007` (qa_base)

Вопрос: Какова трудоемкость технического обслуживания № 1 (ТО-1) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa008` (qa_base)

Вопрос: Какова трудоемкость сезонного технического обслуживания (СО) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa009` (qa_base)

Вопрос: Что входит в ежедневное техническое обслуживание (ЕО) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=-, condition=-, period=1/день
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa010` (qa_base)

Вопрос: Что нужно проверить при подготовке автолифта АЛ 3У-М6 к выезду?

- без лемм: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=подготовка к выезду, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa011` (qa_base)

Вопрос: Что нужно проверить после запуска двигателя автолифта АЛ 3У-М6 при ежедневном обслуживании?

- без лемм: maintenance_level=-, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- леммы без п. 8: maintenance_level=ЕО, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- LEMMA_RULES_VERSION=2: maintenance_level=ЕО, node=-, part=-, operation=после запуска двигателя, condition=-, period=1/день
- Без лемм → леммы: верно. уровень обслуживания стал ЕО
- Без лемм → версия 2: верно. уровень обслуживания стал ЕО

## `qa012` (qa_base)

Вопрос: Как прогреть рабочую жидкость гидросистемы автолифта АЛ 3У-М6 при отрицательной температуре?

- без лемм: maintenance_level=-, node=гидросистема, part=-, operation=прогрев рабочей жидкости, condition=зима, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=зима, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=зима, period=-
- Без лемм → леммы: верно. добавлен слот part=гидрожидкость
- Без лемм → версия 2: верно. добавлен слот part=гидрожидкость

## `qa013` (qa_base)

Вопрос: Сколько минут насос должен работать вхолостую для прогрева рабочей жидкости гидросистемы?

- без лемм: maintenance_level=-, node=гидросистема, part=гидравлическая насосная установка, operation=прогрев рабочей жидкости, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=прогрев рабочей жидкости, condition=-, period=-
- Без лемм → леммы: верно. слот part: гидравлическая насосная установка → гидрожидкость
- Без лемм → версия 2: верно. слот part: гидравлическая насосная установка → гидрожидкость

## `qa014` (qa_base)

Вопрос: Что нужно сделать после окончания работы автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=после окончания работы, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa015` (qa_base)

Вопрос: Как часто проводится санитарная обработка фургона автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa016` (qa_base)

Вопрос: Какие средства нужны для санитарной уборки фургона автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `qa017` (qa_base)

Вопрос: Как приготовить моющий раствор для санитарной уборки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `qa018` (qa_base)

Вопрос: Какой температуры должна быть вода для санитарной уборки фургона?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=санитарная обработка
- Без лемм → версия 2: верно. добавлен слот operation=санитарная обработка

## `qa019` (qa_base)

Вопрос: В каком порядке проводится санитарная уборка фургона автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=санитарная обработка, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa020` (qa_base)

Вопрос: Нужно ли смывать и вытирать поверхность фургона после промывки моющим раствором?

- без лемм: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=фургон, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa021` (qa_base)

Вопрос: Какие работы входят в техническое обслуживание № 1 (ТО-1) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa022` (qa_base)

Вопрос: Как и сколько по времени промывают фильтроэлемент гидросистемы при ТО-1?

- без лемм: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=гидросистема, part=фильтроэлемент, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa023` (qa_base)

Вопрос: Сколько времени занимает смазка шарнирных соединений и направляющих при ТО-1?

- без лемм: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa024` (qa_base)

Вопрос: Какова трудоемкость обслуживания аккумуляторных батарей при ТО-1?

- без лемм: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=ТО-1, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa025` (qa_base)

Вопрос: Какие работы входят в сезонное техническое обслуживание (СО) автолифта АЛ 3У-М6?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa026` (qa_base)

Вопрос: Какова трудоемкость проверки затяжки резьбовых соединений при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=проверка затяжки резьбовых соединений, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=проверка затяжки резьбовых соединений
- Без лемм → версия 2: верно. добавлен слот operation=проверка затяжки резьбовых соединений

## `qa027` (qa_base)

Вопрос: Какова трудоемкость осмотра подшипников роликов стрелы пантографа при СО?

- без лемм: maintenance_level=СО, node=подъемный механизм, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=подъемный механизм, part=-, operation=осмотр подшипников роликов стрелы пантографа, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=осмотр подшипников роликов стрелы пантографа
- Без лемм → версия 2: верно. добавлен слот operation=осмотр подшипников роликов стрелы пантографа

## `qa028` (qa_base)

Вопрос: Какова трудоемкость осмотра роликов передвижной и выдвижной площадок при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=площадки, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=площадки, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=площадки
- Без лемм → версия 2: верно. добавлен слот node=площадки

## `qa029` (qa_base)

Вопрос: Какова трудоемкость проверки и восстановления окраски оборудования при СО?

- без лемм: maintenance_level=СО, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=-, part=-, operation=восстановление лакокрасочного покрытия, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот operation=восстановление лакокрасочного покрытия
- Без лемм → версия 2: верно. добавлен слот operation=восстановление лакокрасочного покрытия

## `qa030` (qa_base)

Вопрос: Что проверяют в электрооборудовании при СО и сколько это занимает?

- без лемм: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=СО, node=электрооборудование, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa031` (qa_base)

Вопрос: Какие работы по техническому обслуживанию автолифта АЛ 3У-М6 выполняются один раз в год?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=1 год
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa032` (qa_base)

Вопрос: Как часто снимают и осматривают пальцы крепления гидроцилиндров подъемного механизма?

- без лемм: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=подъемный механизм, part=пальцы крепления гидроцилиндров, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa033` (qa_base)

Вопрос: Как часто проводится техническое освидетельствование автолифта АЛ 3У-М6 и какова его трудоемкость?

- без лемм: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=техническое освидетельствование, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa034` (qa_base)

Вопрос: Как проверить состояние гидрожидкости автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa035` (qa_base)

Вопрос: Каким нормам должна соответствовать гидрожидкость автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa036` (qa_base)

Вопрос: Какая максимальная рабочая температура гидрожидкости автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa037` (qa_base)

Вопрос: Какое максимально допустимое содержание воды в гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=проверка гидрожидкости на воду, condition=-, period=-
- Без лемм → леммы: ложно. снят слот node=гидросистема; снят слот part=гидрожидкость, хотя текст вопроса его называет; снят слот operation=проверка гидрожидкости на воду
- Без лемм → версия 2: верно. слоты не изменились

## `qa038` (qa_base)

Вопрос: Какая допустимая масса загрязнений гидрожидкости?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa039` (qa_base)

Вопрос: Какому классу чистоты должна соответствовать гидрожидкость для поршневых насосов?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa040` (qa_base)

Вопрос: Как определить, что гидрожидкость загрязнена?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa041` (qa_base)

Вопрос: При каком уровне масла в баке запрещено эксплуатировать автолифт АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=бак гидросистемы, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот node=гидросистема
- Без лемм → версия 2: верно. добавлен слот node=гидросистема; добавлен слот part=бак гидросистемы

## `qa042` (qa_base)

Вопрос: Как заменить гидрожидкость в автолифте АЛ 3У-М6?

- без лемм: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=гидросистема, part=гидрожидкость, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa043` (qa_base)

Вопрос: Что запрещается делать при техническом обслуживании автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa044` (qa_base)

Вопрос: Можно ли сокращать объем работ по техническому обслуживанию и какие работы обязательны?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa045` (qa_base)

Вопрос: Кто допускается к техническому обслуживанию автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=КОМ, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. добавлен слот part=КОМ
- Без лемм → версия 2: верно. слоты не изменились

## `qa046` (qa_base)

Вопрос: Где должно проводиться техническое обслуживание автолифта АЛ 3У-М6 и как оно учитывается?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa047` (qa_base)

Вопрос: Для чего нужно техническое обслуживание автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa048` (qa_base)

Вопрос: Как обслуживать шасси автолифта АЛ 3У-М6?

- без лемм: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=шасси, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa049` (qa_base)

Вопрос: В каких климатических условиях может эксплуатироваться автолифт АЛ 3У-М6?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## `qa050` (qa_base)

Вопрос: Для чего предназначен автолифт АЛ 3У-М6 и где он эксплуатируется?

- без лемм: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- леммы без п. 8: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- LEMMA_RULES_VERSION=2: maintenance_level=-, node=-, part=-, operation=-, condition=-, period=-
- Без лемм → леммы: верно. слоты не изменились
- Без лемм → версия 2: верно. слоты не изменились

## Итог

- Изменившихся вопросов: 84
- Неразмеченных изменений: 0
- Ложных уровней после версии 2: 0
- Ложных изменений итогового состояния «без лемм → версия 2»: 0
- Ложные итоговые изменения: нет
- Ложных изменений промежуточного шага: 15
- Ложные промежуточные изменения: t014, t033, t049, c05a, c05b, d014, h012, h017, h037, h2-01, h2-11, h2-13, h2-18, h2-21, qa037
- Контрольные вопросы с ложным уровнем: нет
- Применённые подтверждения: нет
