# Приёмка H2

- Источник: `C:\Users\PVSte\cli-practice\TRAG-ASSISTANT\assistant_api\data\qa\qa_holdout2.yaml`
- Дата UTC: 2026-12-21T14:12:03.374523+00:00
- decision_accuracy по всем 50: 34.00% (информационно)
- decision_accuracy_in_band: 17/24; нужно 21
- Gate решения: не определён
- factual_answer_accuracy: 78.00% (39/50)
- Ложных direct: 0
- out_of_band_share: 52.00%
- Подтверждённых direct среди direct в полосе: 7/13
- factual_semantic: не выполнялась, gate не является
- Итог: не пройден
- memory_isolation=per_item

## Вне полосы

- `h2-01`: expected_d=0.30548107624053955, причина=None
- `h2-03`: expected_d=0.29065096378326416, причина=None
- `h2-05`: expected_d=0.314866840839386, причина=None
- `h2-06`: expected_d=0.34200894832611084, причина=None
- `h2-08`: expected_d=0.41234976053237915, причина=None
- `h2-09`: expected_d=0.335083544254303, причина=None
- `h2-11`: expected_d=0.2696363925933838, причина=None
- `h2-12`: expected_d=0.32931846380233765, причина=None
- `h2-13`: expected_d=0.38039278984069824, причина=None
- `h2-14`: expected_d=0.4470402002334595, причина=None
- `h2-15`: expected_d=0.3703814148902893, причина=None
- `h2-18`: expected_d=0.269734263420105, причина=None
- `h2-20`: expected_d=0.34868061542510986, причина=None
- `h2-21`: expected_d=0.37435412406921387, причина=None
- `h2-24`: expected_d=0.251725971698761, причина=None
- `h2-25`: expected_d=0.36214494705200195, причина=None
- `h2-27`: expected_d=0.2820437550544739, причина=None
- `h2-28`: expected_d=0.45669233798980713, причина=None
- `h2-31`: expected_d=0.4449446201324463, причина=None
- `h2-32`: expected_d=0.269365131855011, причина=None
- `h2-33`: expected_d=0.3187651038169861, причина=None
- `h2-35`: expected_d=0.3923783302307129, причина=None
- `h2-36`: expected_d=0.29702210426330566, причина=None
- `h2-37`: expected_d=0.38276195526123047, причина=None
- `h2-38`: expected_d=0.5496144890785217, причина=None
- `h2-39`: expected_d=0.4963212013244629, причина=None

## Исходы qa_confirm

- above_hybrid: 30
- confirm_other: 2
- confirm_reject: 2
- confirmed: 7
- intent_mismatch: 1
- no_candidates: 2
- slot_extra: 6

## Ошибки

- `h2-01`: {"id": "h2-01", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.30548107624053955, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-04`: {"id": "h2-04", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": 0.1852802038192749, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
- `h2-08`: {"id": "h2-08", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.41234976053237915, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-09`: {"id": "h2-09", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.335083544254303, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-10`: {"id": "h2-10", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": true, "expected_d": 0.23174238204956055, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
- `h2-13`: {"id": "h2-13", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.38039278984069824, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-16`: {"id": "h2-16", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": 0.2186293601989746, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
- `h2-20`: {"id": "h2-20", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.34868061542510986, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-21`: {"id": "h2-21", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.37435412406921387, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-26`: {"id": "h2-26", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": 0.1664334535598755, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
- `h2-27`: {"id": "h2-27", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.2820437550544739, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-28`: {"id": "h2-28", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.45669233798980713, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-30`: {"id": "h2-30", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": 0.23652029037475586, "expected_reason": null, "completed": true, "qa_reason": "intent_mismatch"}
- `h2-32`: {"id": "h2-32", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.269365131855011, "expected_reason": null, "completed": true, "qa_reason": "confirm_reject"}
- `h2-39`: {"id": "h2-39", "decision_correct": false, "factual_correct": false, "false_direct": false, "in_band": false, "expected_d": 0.4963212013244629, "expected_reason": null, "completed": true, "qa_reason": "above_hybrid"}
- `h2-40`: {"id": "h2-40", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": 0.17567676305770874, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
- `h2-49`: {"id": "h2-49", "decision_correct": false, "factual_correct": true, "false_direct": false, "in_band": true, "expected_d": null, "expected_reason": null, "completed": true, "qa_reason": "slot_extra"}
