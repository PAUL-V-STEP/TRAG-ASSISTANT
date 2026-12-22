# Q-A качество TRAG — gpt-6-luna

Дата UTC: 2026-12-22T08:35:01.722312+00:00
Модель: `openai/gpt-6-luna`, reasoning_effort=`none`
index_version: `a7a044118a60`
SHA: `383c34a659dc5909354ce4b483117b4e2753a7b9+worktree`
memory_isolation=per_item
cache=off

## Три прогона

| Прогон | Пройдено | Доля direct | contrast | no_match | run_id | SHA | Итог |
|---|---:|---:|---:|---:|---|---|---|
| 1 | 91/94 | 88.00% | 1 | 0 | `77ca6d79-a12a-4e4d-871e-363a15333571` | `383c34a659dc5909354ce4b483117b4e2753a7b9+worktree` | не пройден |
| 2 | 91/94 | 94.00% | 1 | 0 | `80f96c94-bb1f-4d86-8547-d5e7d100fd34` | `383c34a659dc5909354ce4b483117b4e2753a7b9+worktree` | не пройден |
| 3 | 91/94 | 94.00% | 1 | 0 | `2bd11b58-6d04-4053-aeeb-da611b49d2e4` | `383c34a659dc5909354ce4b483117b4e2753a7b9+worktree` | не пройден |

**Итог по худшему прогону: 91 / 94**
**Порог 87/94 в каждом прогоне: не пройден**
Доля direct среди match в худшем прогоне: 88.00%
Ошибок contrast: 1; ошибок no_match: 0

Неустойчивых тестов: 4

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
| `t010` |  | direct/qa010/confirmed/pass/confirm=qa010:exact | direct/qa010/confirmed/pass/confirm=qa010:exact | direct/qa010/confirmed/pass/confirm=qa010:exact |
| `t011` |  | direct/qa011/confirmed/pass/confirm=qa011:exact | direct/qa011/confirmed/pass/confirm=qa011:exact | direct/qa011/confirmed/pass/confirm=qa011:exact |
| `t012` | unstable | hybrid/qa012/confirm_scope/pass/confirm=qa012:broader | direct/qa012/confirmed/pass/confirm=qa012:exact | direct/qa012/confirmed/pass/confirm=qa012:exact |
| `t013` |  | direct/qa013/confirmed/pass/confirm=qa013:exact | direct/qa013/confirmed/pass/confirm=qa013:exact | direct/qa013/confirmed/pass/confirm=qa013:exact |
| `t014` |  | direct/qa014/confirmed/pass/confirm=qa014:exact | direct/qa014/confirmed/pass/confirm=qa014:exact | direct/qa014/confirmed/pass/confirm=qa014:exact |
| `t015` |  | direct/qa015/confirmed/pass/confirm=qa015:exact | direct/qa015/confirmed/pass/confirm=qa015:exact | direct/qa015/confirmed/pass/confirm=qa015:exact |
| `t016` |  | direct/qa016/confirmed/pass/confirm=qa016:exact | direct/qa016/confirmed/pass/confirm=qa016:exact | direct/qa016/confirmed/pass/confirm=qa016:exact |
| `t017` |  | direct/qa017/confirmed/pass/confirm=qa017:exact | direct/qa017/confirmed/pass/confirm=qa017:exact | direct/qa017/confirmed/pass/confirm=qa017:exact |
| `t018` |  | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact |
| `t019` |  | direct/qa019/confirmed/pass/confirm=qa019:exact | direct/qa019/confirmed/pass/confirm=qa019:exact | direct/qa019/confirmed/pass/confirm=qa019:exact |
| `t020` |  | direct/qa020/confirmed/pass/confirm=qa020:exact | direct/qa020/confirmed/pass/confirm=qa020:exact | direct/qa020/confirmed/pass/confirm=qa020:exact |
| `t021` |  | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact |
| `t022` |  | direct/qa022/confirmed/pass/confirm=qa022:exact | direct/qa022/confirmed/pass/confirm=qa022:exact | direct/qa022/confirmed/pass/confirm=qa022:exact |
| `t023` |  | direct/qa023/confirmed/pass/confirm=qa023:exact | direct/qa023/confirmed/pass/confirm=qa023:exact | direct/qa023/confirmed/pass/confirm=qa023:exact |
| `t024` |  | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact |
| `t025` |  | direct/qa025/confirmed/pass/confirm=qa025:exact | direct/qa025/confirmed/pass/confirm=qa025:exact | direct/qa025/confirmed/pass/confirm=qa025:exact |
| `t026` |  | direct/qa026/confirmed/pass/confirm=qa026:exact | direct/qa026/confirmed/pass/confirm=qa026:exact | direct/qa026/confirmed/pass/confirm=qa026:exact |
| `t027` | unstable | hybrid/qa027/confirm_scope/pass/confirm=qa027:broader | direct/qa027/confirmed/pass/confirm=qa027:exact | hybrid/qa027/confirm_scope/pass/confirm=qa027:broader |
| `t028` |  | direct/qa028/confirmed/pass/confirm=qa028:exact | direct/qa028/confirmed/pass/confirm=qa028:exact | direct/qa028/confirmed/pass/confirm=qa028:exact |
| `t029` |  | direct/qa029/confirmed/pass/confirm=qa029:exact | direct/qa029/confirmed/pass/confirm=qa029:exact | direct/qa029/confirmed/pass/confirm=qa029:exact |
| `t030` |  | direct/qa030/confirmed/pass/confirm=qa030:exact | direct/qa030/confirmed/pass/confirm=qa030:exact | direct/qa030/confirmed/pass/confirm=qa030:exact |
| `t031` |  | direct/qa031/confirmed/pass/confirm=qa031:exact | direct/qa031/confirmed/pass/confirm=qa031:exact | direct/qa031/confirmed/pass/confirm=qa031:exact |
| `t032` | unstable | hybrid/qa032/confirm_scope/pass/confirm=qa032:broader | direct/qa032/confirmed/pass/confirm=qa032:exact | direct/qa032/confirmed/pass/confirm=qa032:exact |
| `t033` |  | direct/qa033/confirmed/pass/confirm=qa033:exact | direct/qa033/confirmed/pass/confirm=qa033:exact | direct/qa033/confirmed/pass/confirm=qa033:exact |
| `t034` |  | direct/qa034/confirmed/pass/confirm=qa034:exact | direct/qa034/confirmed/pass/confirm=qa034:exact | direct/qa034/confirmed/pass/confirm=qa034:exact |
| `t035` |  | direct/qa035/confirmed/pass/confirm=qa035:exact | direct/qa035/confirmed/pass/confirm=qa035:exact | direct/qa035/confirmed/pass/confirm=qa035:exact |
| `t036` |  | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact |
| `t037` |  | direct/qa037/confirmed/pass/confirm=qa037:exact | direct/qa037/confirmed/pass/confirm=qa037:exact | direct/qa037/confirmed/pass/confirm=qa037:exact |
| `t038` |  | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact |
| `t039` |  | direct/qa039/confirmed/pass/confirm=qa039:exact | direct/qa039/confirmed/pass/confirm=qa039:exact | direct/qa039/confirmed/pass/confirm=qa039:exact |
| `t040` |  | direct/qa040/confirmed/pass/confirm=qa040:exact | direct/qa040/confirmed/pass/confirm=qa040:exact | direct/qa040/confirmed/pass/confirm=qa040:exact |
| `t041` |  | direct/qa041/confirmed/pass/confirm=qa041:exact | direct/qa041/confirmed/pass/confirm=qa041:exact | direct/qa041/confirmed/pass/confirm=qa041:exact |
| `t042` |  | direct/qa042/confirmed/pass/confirm=qa042:exact | direct/qa042/confirmed/pass/confirm=qa042:exact | direct/qa042/confirmed/pass/confirm=qa042:exact |
| `t043` | unstable | hybrid/qa043/confirm_scope/pass/confirm=qa043:narrower | hybrid/qa043/confirm_scope/pass/confirm=qa043:broader | direct/qa043/confirmed/pass/confirm=qa043:exact |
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
| `c03b` |  | direct/qa008/confirmed_wide/pass/confirm=qa008:exact | direct/qa008/confirmed_wide/pass/confirm=qa008:exact | direct/qa008/confirmed_wide/pass/confirm=qa008:exact |
| `c04a` |  | direct/qa037/confirmed/pass/confirm=qa037:exact | direct/qa037/confirmed/pass/confirm=qa037:exact | direct/qa037/confirmed/pass/confirm=qa037:exact |
| `c04b` |  | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact | direct/qa038/confirmed/pass/confirm=qa038:exact |
| `c05a` |  | direct/qa010/confirmed/pass/confirm=qa010:exact | direct/qa010/confirmed/pass/confirm=qa010:exact | direct/qa010/confirmed/pass/confirm=qa010:exact |
| `c05b` |  | direct/qa014/confirmed/pass/confirm=qa014:exact | direct/qa014/confirmed/pass/confirm=qa014:exact | direct/qa014/confirmed/pass/confirm=qa014:exact |
| `c06a` |  | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact | direct/qa021/confirmed/pass/confirm=qa021:exact |
| `c06b` |  | hybrid/qa025/within_hybrid/pass/confirm=-:- | hybrid/qa025/within_hybrid/pass/confirm=-:- | hybrid/qa025/within_hybrid/pass/confirm=-:- |
| `c07a` |  | direct/qa031/confirmed_wide/pass/confirm=qa031:exact | direct/qa031/confirmed_wide/pass/confirm=qa031:exact | direct/qa031/confirmed_wide/pass/confirm=qa031:exact |
| `c07b` |  | direct/qa032/confirmed/pass/confirm=qa032:exact | direct/qa032/confirmed/pass/confirm=qa032:exact | direct/qa032/confirmed/pass/confirm=qa032:exact |
| `c08a` |  | direct/qa015/confirmed/pass/confirm=qa015:exact | direct/qa015/confirmed/pass/confirm=qa015:exact | direct/qa015/confirmed/pass/confirm=qa015:exact |
| `c08b` |  | hybrid/qa015/intent_mismatch/fail/confirm=-:- | hybrid/qa015/intent_mismatch/fail/confirm=-:- | hybrid/qa015/intent_mismatch/fail/confirm=-:- |
| `c09a` |  | direct/qa017/confirmed_wide/pass/confirm=qa017:exact | direct/qa017/confirmed_wide/pass/confirm=qa017:exact | direct/qa017/confirmed_wide/pass/confirm=qa017:exact |
| `c09b` |  | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact | direct/qa018/confirmed/pass/confirm=qa018:exact |
| `c10a` |  | hybrid/qa027/confirm_scope/pass/confirm=qa027:broader | hybrid/qa027/confirm_scope/pass/confirm=qa027:broader | hybrid/qa027/confirm_scope/pass/confirm=qa027:broader |
| `c10b` |  | direct/qa028/confirmed/pass/confirm=qa028:exact | direct/qa028/confirmed/pass/confirm=qa028:exact | direct/qa028/confirmed/pass/confirm=qa028:exact |
| `c11a` |  | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact | direct/qa036/confirmed/pass/confirm=qa036:exact |
| `c11b` |  | direct/qa049/confirmed/pass/confirm=qa049:exact | direct/qa049/confirmed/pass/confirm=qa049:exact | direct/qa049/confirmed/pass/confirm=qa049:exact |
| `c12a` |  | direct/qa022/confirmed/pass/confirm=qa022:exact | direct/qa022/confirmed/pass/confirm=qa022:exact | direct/qa022/confirmed/pass/confirm=qa022:exact |
| `c12b` |  | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact | direct/qa024/confirmed/pass/confirm=qa024:exact |
| `c13a` |  | hybrid/qa003/intent_mismatch/pass/confirm=-:- | hybrid/qa003/intent_mismatch/pass/confirm=-:- | hybrid/qa003/intent_mismatch/pass/confirm=-:- |
| `c13b` |  | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact | direct/qa007/confirmed/pass/confirm=qa007:exact |
| `n01` |  | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other |
| `n02` |  | none/None/unit_out_of_corpus/pass/confirm=-:- | none/None/unit_out_of_corpus/pass/confirm=-:- | none/None/unit_out_of_corpus/pass/confirm=-:- |
| `n03` |  | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other |
| `n04` |  | none/None/level_out_of_corpus/pass/confirm=-:- | none/None/level_out_of_corpus/pass/confirm=-:- | none/None/level_out_of_corpus/pass/confirm=-:- |
| `n05` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n06` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n07` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n08` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n09` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n10` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n11` |  | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- | none/None/above_hybrid/pass/confirm=-:- |
| `n12` |  | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other | none/None/confirm_reject/pass/confirm=none:other |
| `dg1` |  | hybrid/qa007/within_hybrid/pass/confirm=-:- | hybrid/qa007/within_hybrid/pass/confirm=-:- | hybrid/qa007/within_hybrid/pass/confirm=-:- |
| `dg2` |  | hybrid/qa040/within_hybrid/pass/confirm=-:- | hybrid/qa040/within_hybrid/pass/confirm=-:- | hybrid/qa040/within_hybrid/pass/confirm=-:- |
| `dg3` |  | none/None/above_hybrid/fail/confirm=-:- | none/None/above_hybrid/fail/confirm=-:- | none/None/above_hybrid/fail/confirm=-:- |
| `dg4` |  | none/None/None/pass/confirm=-:- | none/None/None/pass/confirm=-:- | none/None/None/pass/confirm=-:- |
| `dg5` |  | hybrid/qa013/within_hybrid/pass/confirm=-:- | hybrid/qa013/within_hybrid/pass/confirm=-:- | hybrid/qa013/within_hybrid/pass/confirm=-:- |
| `dg6` |  | hybrid/qa006/within_hybrid/pass/confirm=-:- | hybrid/qa006/within_hybrid/pass/confirm=-:- | hybrid/qa006/within_hybrid/pass/confirm=-:- |

## Непройденные тесты худшего прогона

- `t004`: decision=hybrid, got=qa025, reason=confirm_switch
- `c08b`: decision=hybrid, got=qa015, reason=intent_mismatch
- `dg3`: decision=none, got=None, reason=above_hybrid

Порог 87/94 — учебный критерий приёмки. Итог считается по худшему из трёх прогонов.
Стоимость unknown не считается фактическим нулём; для неё отдельно показан ledger-резерв.
