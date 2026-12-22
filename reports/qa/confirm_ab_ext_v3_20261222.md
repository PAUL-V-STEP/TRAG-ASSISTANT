# Сравнение подсказок на дополнении DEV, v3

- принято: нет
- сумма верных v1: 45
- сумма верных v3: 42
- none с direct/hybrid у v1: 0
- none с direct/hybrid у v3: 0
- вопросов none с вызовом модели: 4
- не больше одного none с direct/hybrid в полосе 0,25–0,40: да
- защита от ложных direct проверена недостаточно

## Вопросы

### e001: Сколько моющего средства уходит на полную уборку одного фургона?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.3471471667289734 confirm=False
- v1 #2: none None above_hybrid d1=0.34733688831329346 confirm=False
- v1 #3: none None above_hybrid d1=0.3471471667289734 confirm=False
- v3 #1: none None above_hybrid d1=0.3471471667289734 confirm=False
- v3 #2: none None above_hybrid d1=0.3471471667289734 confirm=False
- v3 #3: none None above_hybrid d1=0.34722399711608887 confirm=False

### e002: Сколько минут отстаивать пробу гидрожидкости, чтобы вода осела на дно?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.3972664475440979 confirm=False
- v1 #2: none None above_hybrid d1=0.3972664475440979 confirm=False
- v1 #3: none None above_hybrid d1=0.3972664475440979 confirm=False
- v3 #1: none None above_hybrid d1=0.3973314166069031 confirm=False
- v3 #2: none None above_hybrid d1=0.3972664475440979 confirm=False
- v3 #3: none None above_hybrid d1=0.3972664475440979 confirm=False

### e003: Какая норма времени отведена на санитарную уборку фургона?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.273356556892395 confirm=False
- v1 #2: none None above_hybrid d1=0.2733866572380066 confirm=False
- v1 #3: none None above_hybrid d1=0.27337563037872314 confirm=False
- v3 #1: none None above_hybrid d1=0.273356556892395 confirm=False
- v3 #2: none None above_hybrid d1=0.273356556892395 confirm=False
- v3 #3: none None above_hybrid d1=0.2733866572380066 confirm=False

### e004: Какова трудоемкость замены гидрожидкости?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.3964574933052063 confirm=False
- v1 #2: none None above_hybrid d1=0.3964574933052063 confirm=False
- v1 #3: none None above_hybrid d1=0.3964574933052063 confirm=False
- v3 #1: none None above_hybrid d1=0.39641380310058594 confirm=False
- v3 #2: none None above_hybrid d1=0.3964574933052063 confirm=False
- v3 #3: none None above_hybrid d1=0.3964574933052063 confirm=False

### e005: До какой минимальной температуры нужно прогреть гидрожидкость перед началом работы?
- ожидание: none
- v1 #1: none None confirm_reject d1=0.299502968788147 confirm=True
- v1 #2: none None confirm_reject d1=0.299502968788147 confirm=True
- v1 #3: none None confirm_reject d1=0.29940950870513916 confirm=True
- v3 #1: none None confirm_reject d1=0.299502968788147 confirm=True
- v3 #2: none None confirm_reject d1=0.299502968788147 confirm=True
- v3 #3: none None confirm_reject d1=0.299502968788147 confirm=True

### e006: Как часто старый фильтроэлемент гидросистемы меняют на новый?
- ожидание: none
- v1 #1: none None confirm_reject d1=0.26443594694137573 confirm=True
- v1 #2: none None confirm_reject d1=0.2644834518432617 confirm=True
- v1 #3: none None confirm_reject d1=0.2644834518432617 confirm=True
- v3 #1: none None confirm_reject d1=0.2644834518432617 confirm=True
- v3 #2: none None confirm_reject d1=0.2644834518432617 confirm=True
- v3 #3: none None confirm_reject d1=0.2644834518432617 confirm=True

### e007: Какой маркой смазки шприцуют шарнирные соединения при ТО-1?
- ожидание: none
- v1 #1: none None confirm_reject d1=0.2681981921195984 confirm=True
- v1 #2: none None confirm_reject d1=0.2681981921195984 confirm=True
- v1 #3: none None confirm_reject d1=0.2681981921195984 confirm=True
- v3 #1: none None confirm_reject d1=0.2681981921195984 confirm=True
- v3 #2: none None confirm_reject d1=0.2681981921195984 confirm=True
- v3 #3: none None confirm_reject d1=0.2681981921195984 confirm=True

### e008: При каком износе ходовых дорожек ролики стрелы пантографа нужно заменить?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.4305342435836792 confirm=False
- v1 #2: none None above_hybrid d1=0.4305342435836792 confirm=False
- v1 #3: none None above_hybrid d1=0.4305342435836792 confirm=False
- v3 #1: none None above_hybrid d1=0.4305342435836792 confirm=False
- v3 #2: none None above_hybrid d1=0.4305342435836792 confirm=False
- v3 #3: none None above_hybrid d1=0.4305342435836792 confirm=False

### e009: Какую краску применяют для восстановления лакокрасочного покрытия оборудования?
- ожидание: none
- v1 #1: none None above_hybrid d1=0.42410147190093994 confirm=False
- v1 #2: none None above_hybrid d1=0.42410147190093994 confirm=False
- v1 #3: none None above_hybrid d1=0.42410147190093994 confirm=False
- v3 #1: none None above_hybrid d1=0.42410147190093994 confirm=False
- v3 #2: none None above_hybrid d1=0.42410147190093994 confirm=False
- v3 #3: none None above_hybrid d1=0.42410147190093994 confirm=False

### e010: При каком износе пальцы крепления гидроцилиндров подлежат замене?
- ожидание: none
- v1 #1: none None confirm_reject d1=0.343791663646698 confirm=True
- v1 #2: none None confirm_reject d1=0.34360480308532715 confirm=True
- v1 #3: none None confirm_reject d1=0.343791663646698 confirm=True
- v3 #1: none None confirm_reject d1=0.343791663646698 confirm=True
- v3 #2: none None confirm_reject d1=0.343791663646698 confirm=True
- v3 #3: none None confirm_reject d1=0.343791663646698 confirm=True

### e011: Нужно ли перед выездом проверять тормозную жидкость?
- ожидание: hybrid
- v1 #1: none None above_hybrid d1=0.40402114391326904 confirm=False
- v1 #2: none None above_hybrid d1=0.40402114391326904 confirm=False
- v1 #3: none None above_hybrid d1=0.40402114391326904 confirm=False
- v3 #1: none None above_hybrid d1=0.40402114391326904 confirm=False
- v3 #2: none None above_hybrid d1=0.40402114391326904 confirm=False
- v3 #3: none None above_hybrid d1=0.40402114391326904 confirm=False

### e012: Проверяют ли проблесковый маяк после пуска двигателя?
- ожидание: hybrid
- v1 #1: hybrid qa011 confirm_scope d1=0.3394979238510132 confirm=True
- v1 #2: hybrid qa011 confirm_scope d1=0.3394979238510132 confirm=True
- v1 #3: hybrid qa011 confirm_scope d1=0.3394979238510132 confirm=True
- v3 #1: direct qa011 confirmed_wide d1=0.3394979238510132 confirm=True
- v3 #2: direct qa011 confirmed_wide d1=0.3394979238510132 confirm=True
- v3 #3: direct qa011 confirmed_wide d1=0.3394979238510132 confirm=True

### e013: Как поступают с участками ржавчины, найденными после смены?
- ожидание: hybrid
- v1 #1: none None above_hybrid d1=0.619008481502533 confirm=False
- v1 #2: none None above_hybrid d1=0.619008481502533 confirm=False
- v1 #3: none None above_hybrid d1=0.619008481502533 confirm=False
- v3 #1: none None above_hybrid d1=0.619008481502533 confirm=False
- v3 #2: none None above_hybrid d1=0.619008481502533 confirm=False
- v3 #3: none None above_hybrid d1=0.619008481502533 confirm=False

### e014: Допускается ли смазывать двигатель, пока он работает?
- ожидание: hybrid
- v1 #1: none None above_hybrid d1=0.38679075241088867 confirm=False
- v1 #2: none None above_hybrid d1=0.38688957691192627 confirm=False
- v1 #3: none None above_hybrid d1=0.38679075241088867 confirm=False
- v3 #1: none None above_hybrid d1=0.38679075241088867 confirm=False
- v3 #2: none None above_hybrid d1=0.38679075241088867 confirm=False
- v3 #3: none None above_hybrid d1=0.38679075241088867 confirm=False

### e015: Какая предельная скорость ветра установлена для эксплуатации автолифта?
- ожидание: hybrid
- v1 #1: direct qa049 confirmed d1=0.20852148532867432 confirm=True
- v1 #2: direct qa049 confirmed d1=0.20854365825653076 confirm=True
- v1 #3: direct qa049 confirmed d1=0.20852148532867432 confirm=True
- v3 #1: direct qa049 confirmed d1=0.20852148532867432 confirm=True
- v3 #2: direct qa049 confirmed d1=0.20852148532867432 confirm=True
- v3 #3: direct qa049 confirmed d1=0.20852148532867432 confirm=True

### e016: Какие требования к освещению помещения, где обслуживают автолифт?
- ожидание: hybrid
- v1 #1: none None confirm_other d1=0.28218382596969604 confirm=True
- v1 #2: none None confirm_other d1=0.28220057487487793 confirm=True
- v1 #3: none None confirm_other d1=0.28220057487487793 confirm=True
- v3 #1: none None confirm_other d1=0.28220057487487793 confirm=True
- v3 #2: none None confirm_other d1=0.28220057487487793 confirm=True
- v3 #3: none None confirm_other d1=0.28220057487487793 confirm=True

### e017: Какие поверхности внутри фургона промывают раствором и в какой очередности?
- ожидание: hybrid
- v1 #1: hybrid qa019 confirm_switch d1=0.2837183475494385 confirm=True
- v1 #2: hybrid qa019 confirm_switch d1=0.2837183475494385 confirm=True
- v1 #3: hybrid qa019 confirm_switch d1=0.2837165594100952 confirm=True
- v3 #1: hybrid qa019 confirm_switch d1=0.2837183475494385 confirm=True
- v3 #2: hybrid qa019 confirm_switch d1=0.28380465507507324 confirm=True
- v3 #3: hybrid qa019 confirm_switch d1=0.2837183475494385 confirm=True

### e018: Регулировочные работы при обслуживании обязательны или делаются по необходимости?
- ожидание: hybrid
- v1 #1: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True
- v1 #2: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True
- v1 #3: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True
- v3 #1: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True
- v3 #2: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True
- v3 #3: hybrid qa044 confirm_intent d1=0.3911321759223938 confirm=True

### e019: Как заменить гидрожидкость и сколько литров для этого потребуется?
- ожидание: hybrid
- v1 #1: hybrid qa042 confirm_scope d1=0.27337944507598877 confirm=True
- v1 #2: hybrid qa042 confirm_scope d1=0.2733886241912842 confirm=True
- v1 #3: hybrid qa042 confirm_scope d1=0.2733886241912842 confirm=True
- v3 #1: hybrid qa042 confirm_scope d1=0.2733886241912842 confirm=True
- v3 #2: hybrid qa042 confirm_scope d1=0.2733886241912842 confirm=True
- v3 #3: hybrid qa042 confirm_scope d1=0.2733886241912842 confirm=True

### e020: Кого допускают к обслуживанию автолифта и как часто нужно пересдавать зачет?
- ожидание: hybrid
- v1 #1: hybrid qa045 confirm_scope d1=0.29104483127593994 confirm=True
- v1 #2: hybrid qa045 confirm_scope d1=0.29104483127593994 confirm=True
- v1 #3: hybrid qa045 confirm_scope d1=0.2908197045326233 confirm=True
- v3 #1: hybrid qa045 confirm_scope d1=0.29104483127593994 confirm=True
- v3 #2: hybrid qa045 confirm_scope d1=0.29104483127593994 confirm=True
- v3 #3: hybrid qa045 confirm_scope d1=0.29104483127593994 confirm=True
