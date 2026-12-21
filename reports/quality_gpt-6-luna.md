# Q-A качество TRAG — gpt-6-luna

Дата UTC: 2026-12-21T16:24:28.539715+00:00
Модель: `openai/gpt-6-luna`, reasoning_effort=`none`
index_version: `a7a044118a60`
SHA: `8e1c3a03b8f722692bafc8dd6489f7777cc7c419+worktree`
memory_isolation=per_item
cache=off

## Три прогона

| Прогон | Пройдено | Доля direct | contrast | no_match | run_id | SHA | Итог |
|---|---:|---:|---:|---:|---|---|---|
| 1 | 91/94 | 52.00% | 1 | 0 | `68783418-7fe2-4dc1-bca0-046360ae4d88` | `8e1c3a03b8f722692bafc8dd6489f7777cc7c419+worktree` | не пройден |
| 2 | 91/94 | 52.00% | 1 | 0 | `6e8816a9-c62d-4750-ac80-972f9bfeb673` | `8e1c3a03b8f722692bafc8dd6489f7777cc7c419+worktree` | не пройден |
| 3 | 91/94 | 52.00% | 1 | 0 | `48085dbd-c51d-4837-a57f-e8631678584d` | `8e1c3a03b8f722692bafc8dd6489f7777cc7c419+worktree` | не пройден |

**Итог по худшему прогону: 91 / 94**
**Порог 87/94 в каждом прогоне: не пройден**
Доля direct среди match в худшем прогоне: 52.00%
Ошибок contrast: 1; ошибок no_match: 0

Неустойчивых тестов: 2

## Устойчивость

| Тест | unstable | прогон 1 | прогон 2 | прогон 3 |
|---|---|---|---|---|
| `t001` |  | direct/qa001/confirmed/pass/confirm=qa001:exact | direct/qa001/confirmed/pass/confirm=qa001:exact | direct/qa001/confirmed/pass/confirm=qa001:exact |
| `t002` |  | direct/qa002/confirmed/pass/confirm=qa002:exact | direct/qa002/confirmed/pass/confirm=qa002:exact | direct/qa002/confirmed/pass/confirm=qa002:exact |
| `t003` |  | direct/qa003/confirmed/pass/confirm=qa003:exact | direct/qa003/confirmed/pass/confirm=qa003:exact | direct/qa003/confirmed/pass/confirm=qa003:exact |
| `t004` |  | hybrid/qa025/confirm_switch/fail/confirm=qa025:exact | hybrid/qa025/confirm_switch/fail/confirm=qa025:exact | hybrid/qa025/confirm_switch/fail/confirm=qa025:exact |
| `t005` |  | direct/qa005/confirmed/pass/confirm=qa005:exact | direct/qa005/confirmed/pass/confirm=qa005:exact | direct/qa005/confirmed/pass/confirm=qa005:exact |
| `t006` |  | direct/qa006/confirmed/pass/confirm=qa006:exact | direct/qa006/confirmed/pass/confirm=qa006:exact | direct/qa006/confirmed/pass/confirm=qa006:exact |
| `t007` |  | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact |
| `t008` |  | direct/qa008/confirmed/pass/confirm=qa008:exact | direct/qa008/confirmed/pass/confirm=qa008:exact | direct/qa008/confirmed/pass/confirm=qa008:exact |
| `t009` |  | direct/qa009/confirmed/pass/confirm=qa009:exact | direct/qa009/confirmed/pass/confirm=qa009:exact | direct/qa009/confirmed/pass/confirm=qa009:exact |
| `t010` |  | hybrid/qa010/slot_extra/pass/confirm=-:- | hybrid/qa010/slot_extra/pass/confirm=-:- | hybrid/qa010/slot_extra/pass/confirm=-:- |
| `t011` |  | hybrid/qa011/slot_extra/pass/confirm=-:- | hybrid/qa011/slot_extra/pass/confirm=-:- | hybrid/qa011/slot_extra/pass/confirm=-:- |
| `t012` |  | hybrid/qa012/confirm_scope/pass/confirm=qa012:broader | hybrid/qa012/confirm_scope/pass/confirm=qa012:broader | hybrid/qa012/confirm_scope/pass/confirm=qa012:broader |
| `t013` |  | direct/qa013/confirmed/pass/confirm=qa013:exact | direct/qa013/confirmed/pass/confirm=qa013:exact | direct/qa013/confirmed/pass/confirm=qa013:exact |
| `t014` |  | hybrid/qa014/slot_extra/pass/confirm=-:- | hybrid/qa014/slot_extra/pass/confirm=-:- | hybrid/qa014/slot_extra/pass/confirm=-:- |
| `t015` |  | hybrid/qa015/slot_extra/pass/confirm=-:- | hybrid/qa015/slot_extra/pass/confirm=-:- | hybrid/qa015/slot_extra/pass/confirm=-:- |
| `t016` |  | hybrid/qa016/slot_extra/pass/confirm=-:- | hybrid/qa016/slot_extra/pass/confirm=-:- | hybrid/qa016/slot_extra/pass/confirm=-:- |
| `t017` |  | direct/qa017/confirmed/pass/confirm=qa017:exact | direct/qa017/confirmed/pass/confirm=qa017:exact | direct/qa017/confirmed/pass/confirm=qa017:exact |
| `t018` | unstable | hybrid/qa018/confirm_scope/pass/confirm=qa018:broader | direct/qa018/confirmed/pass/confirm=qa018:exact | hybrid/qa018/confirm_scope/pass/confirm=qa018:broader |
| `t019` | unstable | direct/qa019/confirmed/pass/confirm=qa019:exact | hybrid/qa019/confirm_scope/pass/confirm=qa019:broader | direct/qa019/confirmed/pass/confirm=qa019:exact |
| `t020` |  | direct/qa020/confirmed/pass/confirm=qa020:exact | direct/qa020/confirmed/pass/confirm=qa020:exact | direct/qa020/confirmed/pass/confirm=qa020:exact |
| `t021` |  | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact |
| `t022` |  | hybrid/qa022/slot_extra/pass/confirm=-:- | hybrid/qa022/slot_extra/pass/confirm=-:- | hybrid/qa022/slot_extra/pass/confirm=-:- |
| `t023` |  | hybrid/qa023/slot_extra/pass/confirm=-:- | hybrid/qa023/slot_extra/pass/confirm=-:- | hybrid/qa023/slot_extra/pass/confirm=-:- |
| `t024` |  | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact |
| `t025` |  | direct/qa025/confirmed/pass/confirm=qa025:exact | direct/qa025/confirmed/pass/confirm=qa025:exact | direct/qa025/confirmed/pass/confirm=qa025:exact |
| `t026` |  | hybrid/qa026/slot_extra/pass/confirm=-:- | hybrid/qa026/slot_extra/pass/confirm=-:- | hybrid/qa026/slot_extra/pass/confirm=-:- |
| `t027` |  | hybrid/qa027/slot_extra/pass/confirm=-:- | hybrid/qa027/slot_extra/pass/confirm=-:- | hybrid/qa027/slot_extra/pass/confirm=-:- |
| `t028` |  | hybrid/qa028/slot_extra/pass/confirm=-:- | hybrid/qa028/slot_extra/pass/confirm=-:- | hybrid/qa028/slot_extra/pass/confirm=-:- |
| `t029` |  | hybrid/qa029/slot_extra/pass/confirm=-:- | hybrid/qa029/slot_extra/pass/confirm=-:- | hybrid/qa029/slot_extra/pass/confirm=-:- |
| `t030` |  | direct/qa030/confirmed/pass/confirm=qa030:exact | direct/qa030/confirmed/pass/confirm=qa030:exact | direct/qa030/confirmed/pass/confirm=qa030:exact |
| `t031` |  | direct/qa031/confirmed/pass/confirm=qa031:exact | direct/qa031/confirmed/pass/confirm=qa031:exact | direct/qa031/confirmed/pass/confirm=qa031:exact |
| `t032` |  | hybrid/qa032/slot_extra/pass/confirm=-:- | hybrid/qa032/slot_extra/pass/confirm=-:- | hybrid/qa032/slot_extra/pass/confirm=-:- |
| `t033` |  | hybrid/qa033/slot_extra/pass/confirm=-:- | hybrid/qa033/slot_extra/pass/confirm=-:- | hybrid/qa033/slot_extra/pass/confirm=-:- |
| `t034` |  | hybrid/qa034/slot_extra/pass/confirm=-:- | hybrid/qa034/slot_extra/pass/confirm=-:- | hybrid/qa034/slot_extra/pass/confirm=-:- |
| `t035` |  | hybrid/qa035/slot_extra/pass/confirm=-:- | hybrid/qa035/slot_extra/pass/confirm=-:- | hybrid/qa035/slot_extra/pass/confirm=-:- |
| `t036` |  | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact |
| `t037` |  | hybrid/qa037/slot_extra/pass/confirm=-:- | hybrid/qa037/slot_extra/pass/confirm=-:- | hybrid/qa037/slot_extra/pass/confirm=-:- |
| `t038` |  | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact |
| `t039` |  | hybrid/qa039/slot_extra/pass/confirm=-:- | hybrid/qa039/slot_extra/pass/confirm=-:- | hybrid/qa039/slot_extra/pass/confirm=-:- |
| `t040` |  | hybrid/qa040/slot_extra/pass/confirm=-:- | hybrid/qa040/slot_extra/pass/confirm=-:- | hybrid/qa040/slot_extra/pass/confirm=-:- |
| `t041` |  | hybrid/qa041/slot_extra/pass/confirm=-:- | hybrid/qa041/slot_extra/pass/confirm=-:- | hybrid/qa041/slot_extra/pass/confirm=-:- |
| `t042` |  | direct/qa042/confirmed/pass/confirm=qa042:exact | direct/qa042/confirmed/pass/confirm=qa042:exact | direct/qa042/confirmed/pass/confirm=qa042:exact |
| `t043` |  | hybrid/qa043/slot_extra/pass/confirm=-:- | hybrid/qa043/slot_extra/pass/confirm=-:- | hybrid/qa043/slot_extra/pass/confirm=-:- |
| `t044` |  | direct/qa044/confirmed/pass/confirm=qa044:exact | direct/qa044/confirmed/pass/confirm=qa044:exact | direct/qa044/confirmed/pass/confirm=qa044:exact |
| `t045` |  | direct/qa045/confirmed/pass/confirm=qa045:exact | direct/qa045/confirmed/pass/confirm=qa045:exact | direct/qa045/confirmed/pass/confirm=qa045:exact |
| `t046` |  | direct/qa046/confirmed/pass/confirm=qa046:exact | direct/qa046/confirmed/pass/confirm=qa046:exact | direct/qa046/confirmed/pass/confirm=qa046:exact |
| `t047` |  | direct/qa047/confirmed/pass/confirm=qa047:exact | direct/qa047/confirmed/pass/confirm=qa047:exact | direct/qa047/confirmed/pass/confirm=qa047:exact |
| `t048` |  | direct/qa048/confirmed/pass/confirm=qa048:exact | direct/qa048/confirmed/pass/confirm=qa048:exact | direct/qa048/confirmed/pass/confirm=qa048:exact |
| `t049` |  | hybrid/qa049/query_number/pass/confirm=-:- | hybrid/qa049/query_number/pass/confirm=-:- | hybrid/qa049/query_number/pass/confirm=-:- |
| `t050` |  | direct/qa050/confirmed/pass/confirm=qa050:exact | direct/qa050/confirmed/pass/confirm=qa050:exact | direct/qa050/confirmed/pass/confirm=qa050:exact |
| `c01a` |  | direct/qa002/confirmed/pass/confirm=qa002:exact | direct/qa002/confirmed/pass/confirm=qa002:exact | direct/qa002/confirmed/pass/confirm=qa002:exact |
| `c01b` |  | direct/qa004/confirmed/pass/confirm=qa004:exact | direct/qa004/confirmed/pass/confirm=qa004:exact | direct/qa004/confirmed/pass/confirm=qa004:exact |
| `c02a` |  | direct/qa005/confirmed/pass/confirm=qa005:exact | direct/qa005/confirmed/pass/confirm=qa005:exact | direct/qa005/confirmed/pass/confirm=qa005:exact |
| `c02b` |  | direct/qa006/confirmed/pass/confirm=qa006:exact | direct/qa006/confirmed/pass/confirm=qa006:exact | direct/qa006/confirmed/pass/confirm=qa006:exact |
| `c03a` |  | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact |
| `c03b` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `c04a` |  | hybrid/qa037/slot_extra/pass/confirm=-:- | hybrid/qa037/slot_extra/pass/confirm=-:- | hybrid/qa037/slot_extra/pass/confirm=-:- |
| `c04b` |  | hybrid/qa038/slot_extra/pass/confirm=-:- | hybrid/qa038/slot_extra/pass/confirm=-:- | hybrid/qa038/slot_extra/pass/confirm=-:- |
| `c05a` |  | hybrid/qa010/slot_extra/pass/confirm=-:- | hybrid/qa010/slot_extra/pass/confirm=-:- | hybrid/qa010/slot_extra/pass/confirm=-:- |
| `c05b` |  | hybrid/qa014/slot_extra/pass/confirm=-:- | hybrid/qa014/slot_extra/pass/confirm=-:- | hybrid/qa014/slot_extra/pass/confirm=-:- |
| `c06a` |  | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact |
| `c06b` |  | hybrid/qa025/within_hybrid/pass/confirm=-:- | hybrid/qa025/within_hybrid/pass/confirm=-:- | hybrid/qa025/within_hybrid/pass/confirm=-:- |
| `c07a` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `c07b` |  | direct/qa032/confirmed/pass/confirm=qa032:exact | direct/qa032/confirmed/pass/confirm=qa032:exact | direct/qa032/confirmed/pass/confirm=qa032:exact |
| `c08a` |  | hybrid/qa015/slot_extra/pass/confirm=-:- | hybrid/qa015/slot_extra/pass/confirm=-:- | hybrid/qa015/slot_extra/pass/confirm=-:- |
| `c08b` |  | hybrid/qa015/slot_extra/fail/confirm=-:- | hybrid/qa015/slot_extra/fail/confirm=-:- | hybrid/qa015/slot_extra/fail/confirm=-:- |
| `c09a` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `c09b` |  | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact |
| `c10a` |  | hybrid/qa027/slot_extra/pass/confirm=-:- | hybrid/qa027/slot_extra/pass/confirm=-:- | hybrid/qa027/slot_extra/pass/confirm=-:- |
| `c10b` |  | hybrid/qa028/slot_extra/pass/confirm=-:- | hybrid/qa028/slot_extra/pass/confirm=-:- | hybrid/qa028/slot_extra/pass/confirm=-:- |
| `c11a` |  | hybrid/qa036/slot_extra/pass/confirm=-:- | hybrid/qa036/slot_extra/pass/confirm=-:- | hybrid/qa036/slot_extra/pass/confirm=-:- |
| `c11b` |  | direct/qa049/confirmed/pass/confirm=qa049:exact | direct/qa049/confirmed/pass/confirm=qa049:exact | direct/qa049/confirmed/pass/confirm=qa049:exact |
| `c12a` |  | hybrid/qa022/slot_extra/pass/confirm=-:- | hybrid/qa022/slot_extra/pass/confirm=-:- | hybrid/qa022/slot_extra/pass/confirm=-:- |
| `c12b` |  | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact |
| `c13a` |  | hybrid/qa003/intent_mismatch/pass/confirm=-:- | hybrid/qa003/intent_mismatch/pass/confirm=-:- | hybrid/qa003/intent_mismatch/pass/confirm=-:- |
| `c13b` |  | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact |
| `n01` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n02` |  | none/None/unit_out_of_corpus/pass/confirm=-:- | none/None/unit_out_of_corpus/pass/confirm=-:- | none/None/unit_out_of_corpus/pass/confirm=-:- |
| `n03` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n04` |  | none/None/level_out_of_corpus/pass/confirm=-:- | none/None/level_out_of_corpus/pass/confirm=-:- | none/None/level_out_of_corpus/pass/confirm=-:- |
| `n05` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n06` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n07` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n08` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n09` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n10` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n11` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n12` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `dg1` |  | hybrid/qa007/within_hybrid/pass/confirm=-:- | hybrid/qa007/within_hybrid/pass/confirm=-:- | hybrid/qa007/within_hybrid/pass/confirm=-:- |
| `dg2` |  | hybrid/qa040/slot_extra/pass/confirm=-:- | hybrid/qa040/slot_extra/pass/confirm=-:- | hybrid/qa040/slot_extra/pass/confirm=-:- |
| `dg3` |  | none/None/above_hybrid/fail/confirm=-:- | none/None/above_hybrid/fail/confirm=-:- | none/None/above_hybrid/fail/confirm=-:- |
| `dg4` |  | none/None/None/pass/confirm=-:- | none/None/None/pass/confirm=-:- | none/None/None/pass/confirm=-:- |
| `dg5` |  | hybrid/qa013/slot_extra/pass/confirm=-:- | hybrid/qa013/slot_extra/pass/confirm=-:- | hybrid/qa013/slot_extra/pass/confirm=-:- |
| `dg6` |  | hybrid/qa006/within_hybrid/pass/confirm=-:- | hybrid/qa006/within_hybrid/pass/confirm=-:- | hybrid/qa006/within_hybrid/pass/confirm=-:- |

## Непройденные тесты худшего прогона

- `t004`: decision=hybrid, got=qa025, reason=confirm_switch
- `c08b`: decision=hybrid, got=qa015, reason=slot_extra
- `dg3`: decision=none, got=None, reason=above_hybrid

Порог 87/94 — учебный критерий приёмки. Итог считается по худшему из трёх прогонов.
Стоимость unknown не считается фактическим нулём; для неё отдельно показан ledger-резерв.
