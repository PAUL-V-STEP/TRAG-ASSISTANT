# Регрессия H2

- Назначение: регрессия; gate — факты не менее 43 из 50 и 0 ложных direct
- SHA-256 набора: `8b3226e911646907d999a77b63f43ce21e4fab9aa5ab768f9baab26372774a39`
- Источник: `qa_holdout2.yaml`
- Дата UTC: 2026-12-26T19:44:30.156444+00:00
- decision_accuracy по всем 50: 58.00% (информационно)
- decision_accuracy_in_band: 28/44; нужно 38
- Gate решения: не пройден (информационно)
- factual_answer_accuracy: 92.00% (46/50)
- factual_strict: 44/50 (информационно)
- Ложных direct: 0
- direct_over_hybrid: 0
- out_of_band_share: 12.00%
- Подтверждённых direct среди direct в полосе: 17/27
- Решения второго шага по пунктам ответа: 1, верных 1, неверных 0
- factual_semantic: не выполнялась, gate не является
- Итог: пройден
- memory_isolation=per_item

## Вне полосы

- `h2-08`: expected_d=0.41234976053237915, причина=None
- `h2-14`: expected_d=0.4470402002334595, причина=None
- `h2-28`: expected_d=0.45675039291381836, причина=None
- `h2-31`: expected_d=0.4449356198310852, причина=None
- `h2-38`: expected_d=0.5493428111076355, причина=None
- `h2-39`: expected_d=0.418920636177063, причина=None

## Исходы qa_confirm

- above_hybrid: 17
- confirm_item: 1
- confirm_other: 4
- confirm_reject: 5
- confirm_scope: 2
- confirmed: 11
- confirmed_wide: 6
- intent_mismatch: 2
- no_candidates: 1
- slot_soft: 1

## Ошибки

- `h2-01`: {"id": "h2-01", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3054829239845276, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-03`: {"id": "h2-03", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.29065096378326416, "expected_reason": null, "completed": true, "qa_reason": "intent_mismatch", "qa_step": 1}
- `h2-04`: {"id": "h2-04", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.1852802038192749, "expected_reason": null, "completed": true, "qa_reason": "confirm_scope", "qa_step": 1}
- `h2-06`: {"id": "h2-06", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.34200894832611084, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-09`: {"id": "h2-09", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3350628614425659, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-12`: {"id": "h2-12", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.32931846380233765, "expected_reason": null, "completed": true, "qa_reason": "slot_soft", "qa_step": 1}
- `h2-15`: {"id": "h2-15", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.347551167011261, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
- `h2-20`: {"id": "h2-20", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3486554026603699, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-24`: {"id": "h2-24", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.2516965866088867, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
- `h2-30`: {"id": "h2-30", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.23649024963378906, "expected_reason": null, "completed": true, "qa_reason": "intent_mismatch", "qa_step": 1}
- `h2-32`: {"id": "h2-32", "decision_correct": false, "factual_correct": true, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.2692968249320984, "expected_reason": null, "completed": true, "qa_reason": "confirm_reject", "qa_step": 1}
- `h2-33`: {"id": "h2-33", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3187651038169861, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-34`: {"id": "h2-34", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.17696881294250488, "expected_reason": null, "completed": true, "qa_reason": "confirm_reject", "qa_step": 1}
- `h2-35`: {"id": "h2-35", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.3923783302307129, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-36`: {"id": "h2-36", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.2970470190048218, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-37`: {"id": "h2-37", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "in_band": true, "expected_d": 0.38277971744537354, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid", "qa_step": 1}
- `h2-39`: {"id": "h2-39", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "in_band": false, "expected_d": 0.418920636177063, "expected_reason": null, "completed": true, "qa_reason": "confirm_other", "qa_step": 1}
