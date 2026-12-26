# Holdout Q-A

- Источник: `C:\Users\PVSte\cli-practice\TRAG-ASSISTANT\assistant_api\data\qa\qa_holdout.yaml`
- Дата UTC: 2026-12-26T19:41:44.682773+00:00
- decision_accuracy: 66.00% (33/50); не gate
- factual_answer_accuracy: 96.00% (48/50)
- factual_strict: 48/50 (информационно)
- Ложных direct: 0
- direct_over_hybrid: 4
- Смен темы: 0
- Gate: пройден
- memory_isolation=per_item

Gate H1: не менее 43/50 по фактам, 0 смен темы и 0 ложных direct. decision_accuracy публикуется и gate не является.
Holdout не использовался для настройки paraphrases, rerank или порогов.

## Ошибки
- `h002`: {"id": "h002", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h006`: {"id": "h006", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h007`: {"id": "h007", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h008`: {"id": "h008", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h013`: {"id": "h013", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h014`: {"id": "h014", "decision_correct": false, "factual_correct": false, "factual_strict": false, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h015`: {"id": "h015", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h016`: {"id": "h016", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h025`: {"id": "h025", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h030`: {"id": "h030", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h032`: {"id": "h032", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": true, "topic_changed": false, "completed": true}
- `h033`: {"id": "h033", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h035`: {"id": "h035", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h036`: {"id": "h036", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": false, "topic_changed": false, "completed": true}
- `h038`: {"id": "h038", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": true, "topic_changed": false, "completed": true}
- `h039`: {"id": "h039", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": true, "topic_changed": false, "completed": true}
- `h040`: {"id": "h040", "decision_correct": false, "factual_correct": true, "factual_strict": true, "false_direct": false, "direct_over_hybrid": true, "topic_changed": false, "completed": true}
