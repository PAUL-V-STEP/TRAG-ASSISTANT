# Приёмка H3

- Назначение: приёмка; gate — факты не менее 43 из 50 и 0 ложных direct (ТЗ 1.4.26, 5.10.6 п. 5)
- SHA-256 набора: `fc98cde8206ebaa338031405622b4b70e9f12a69fd0b0d57590a95193de95934`
- Источник: `qa_holdout3.yaml`
- Дата UTC: 2026-12-26T20:21:38.997912+00:00
- decision_accuracy по всем 50: 54.00% (информационно)
- decision_accuracy_in_band: 27/37; нужно 32 (информационно)
- Прежний порог решений 85%: не достигнут (информационно)
- Порог точности решений 85% снят решением владельца от 26.12.2026 после результатов H2 (28 из 44); этот прогон не подтверждает качество выбора записи.
- Условие 1, факты не менее 43 из 50: выполнено
- Условие 2, ложных direct 0: выполнено
- factual_answer_accuracy: 94.00% (47/50)
- factual_strict: 40/50 (информационно)
- Ложных direct: 0
- direct_over_hybrid: 0
- out_of_band_share: 26.00%
- Подтверждённых direct среди direct в полосе: 14/23
- Решения второго шага по пунктам ответа: 0, верных 0, неверных 0
- factual_semantic: не выполнялась, gate не является
- Итог: пройден
- memory_isolation=per_item

## Вне полосы

- `h3-06`: expected_d=0.43887990713119507, причина=None
- `h3-10`: expected_d=0.41403716802597046, причина=None
- `h3-12`: expected_d=0.45014476776123047, причина=None
- `h3-13`: expected_d=0.5181653499603271, причина=None
- `h3-14`: expected_d=0.5017732381820679, причина=None
- `h3-20`: expected_d=0.462055504322052, причина=None
- `h3-22`: expected_d=0.4318837523460388, причина=None
- `h3-31`: expected_d=0.5514957308769226, причина=None
- `h3-33`: expected_d=0.5282535552978516, причина=None
- `h3-34`: expected_d=0.6721824407577515, причина=None
- `h3-36`: expected_d=0.5749079585075378, причина=None
- `h3-37`: expected_d=0.5353884696960449, причина=None
- `h3-40`: expected_d=0.6256037950515747, причина=None

## Исходы qa_confirm

- above_hybrid: 21
- confirm_intent: 1
- confirm_other: 5
- confirm_reject: 1
- confirm_scope: 5
- confirmed: 6
- confirmed_wide: 8
- intent_mismatch: 2
- within_hybrid: 1

## Ошибки

- `h3-04`: {"id": "h3-04", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.32698702812194824, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
- `h3-09`: {"id": "h3-09", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3737637996673584, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h3-11`: {"id": "h3-11", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.33113837242126465, "expected_reason": null, "completed": true, "qa_reason": "confirm_scope", "qa_step": 1}
- `h3-16`: {"id": "h3-16", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.19784581661224365, "expected_reason": null, "completed": true, "qa_reason": "intent_mismatch", "qa_step": 1}
- `h3-17`: {"id": "h3-17", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.21690654754638672, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
- `h3-19`: {"id": "h3-19", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.19514131546020508, "expected_reason": null, "completed": true, "qa_reason": "confirm_intent", "qa_step": 1}
- `h3-21`: {"id": "h3-21", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.24759453535079956, "expected_reason": null, "completed": true, "qa_reason": "within_hybrid", "qa_step": 1}
- `h3-28`: {"id": "h3-28", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.29722368717193604, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h3-29`: {"id": "h3-29", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.34354686737060547, "expected_reason": null, "completed": true, "qa_reason": "intent_mismatch", "qa_step": 1}
- `h3-38`: {"id": "h3-38", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.27878427505493164, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
- `h3-40`: {"id": "h3-40", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": false, "expected_d": 0.6256037950515747, "expected_reason": null, "completed": true, "qa_reason": "confirm_scope", "qa_step": 1}
