# Agent evaluation: smoke

Run `038de3ec-a435-46d8-818d-d9367de54275`, model `None`, 2/2 inputs completed without manual intervention, 3.4 s.

| case | agent group | task_completion | record_coverage | tool_selection | tool_input_accuracy | tool_call_success | tool_output_utilization | task_adherence | groundedness | trajectory_superset | trajectory_order | value_accuracy | grand_total_recovered |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| godown | ocr / scanned Hindi table | 1.00 | 0.82 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 0.46 | 0.83 |
| cgswc | web_table / HTML | 1.00 | 0.52 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | – | – |

## By agent group (mean of applicable evaluators)

- **ocr / scanned Hindi table**: task_completion 1.00, record_coverage 0.82, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 0.46, grand_total_recovered 0.83
- **web_table / HTML**: task_completion 1.00, record_coverage 0.52, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00

## Whole workflow

- task_completion: 1.000
- record_coverage: 0.670
- tool_selection: 1.000
- tool_call_success: 1.000
- tool_output_utilization: 1.000
- groundedness: 0.998
- trajectory_superset: 1.000
- trajectory_order: 1.000
- value_accuracy: 0.457
- grand_total_recovered: 0.834

## Evaluator comments

**godown** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 265 of 325 expected; quarantined 64
- tool_selection: agents=['ocr'] pages correctly routed 8/8
- tool_call_success: 20/20 tool calls ok
- tool_output_utilization: 329 of 329 candidates accounted for
- groundedness: 264/265 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: page 1 capacity_value: 21/46 reference values loaded correctly; 21/21 of loaded rows correct (value precision 1.00)
- grand_total_recovered: sum of loaded capacities 2379425 vs stated grand total 2852248

**cgswc** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 74 of 141 expected; quarantined 67
- tool_selection: agents=['web_table']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 141 of 141 candidates accounted for
- groundedness: 74/74 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
