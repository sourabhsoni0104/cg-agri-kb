# Agent evaluation: baseline

Run `3cb3e47d-501c-408a-8b8f-7031d1e9b4e8`, model `mlx-community/Llama-3.2-3B-Instruct-4bit`, 9/11 inputs completed without manual intervention, 286.1 s.

| case | agent group | task_completion | record_coverage | tool_selection | tool_input_accuracy | tool_call_success | tool_output_utilization | task_adherence | groundedness | trajectory_superset | trajectory_order | value_accuracy | grand_total_recovered |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| godown | ocr / scanned Hindi table | 1.00 | 0.97 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 0.87 | 0.97 |
| kms2425 | ocr / scanned Hindi policy (+ model) | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – | 0.95 | 1.00 | 1.00 | 0.86 | – |
| kms2324 | ocr / scanned Hindi policy (+ model) | 0.00 | – | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 0.00 | – |
| imd | document + ocr / mixed digital Hindi bulletin (+ model) | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – |
| cgswc | web_table / HTML | 1.00 | 0.72 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_kms | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – |
| nasa_oct | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – |
| tendu | document / Kruti Dev gazette | 1.00 | – | 1.00 | 1.00 | 1.00 | – | 1.00 | – | 1.00 | 1.00 | – | – |
| press | document / negative control | 1.00 | – | 1.00 | – | 1.00 | – | 1.00 | – | 1.00 | 1.00 | – | – |
| agmarknet | collector / CAPTCHA gated | 1.00 | – | 1.00 | – | – | – | – | – | – | – | – | – |
| ogd | collector / key gated | 1.00 | – | 1.00 | – | – | – | – | – | – | – | – | – |

## By agent group (mean of applicable evaluators)

- **ocr / scanned Hindi table**: task_completion 1.00, record_coverage 0.97, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 0.87, grand_total_recovered 0.97
- **ocr / scanned Hindi policy (+ model)**: task_completion 0.50, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 0.95, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 0.43
- **document + ocr / mixed digital Hindi bulletin (+ model)**: task_completion 1.00, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 1.00
- **web_table / HTML**: task_completion 1.00, record_coverage 0.72, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **structured_data / API**: task_completion 1.00, record_coverage 1.00, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 1.00
- **document / Kruti Dev gazette**: task_completion 1.00, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, task_adherence 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **document / negative control**: task_completion 1.00, tool_selection 1.00, tool_call_success 1.00, task_adherence 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **collector / CAPTCHA gated**: task_completion 1.00, tool_selection 1.00
- **collector / key gated**: task_completion 1.00, tool_selection 1.00

## Whole workflow

- task_completion: 0.909
- record_coverage: 0.922
- tool_selection: 1.000
- tool_call_success: 1.000
- tool_output_utilization: 1.000
- groundedness: 0.988
- trajectory_superset: 1.000
- trajectory_order: 1.000
- value_accuracy: 0.789
- grand_total_recovered: 0.967
- tool_input_accuracy: 1.000
- task_adherence: 1.000

## Evaluator comments

**godown** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 316 of 325 expected; quarantined 11
- tool_selection: agents=['ocr'] pages correctly routed 8/8
- tool_call_success: 27/27 tool calls ok
- tool_output_utilization: 327 of 327 candidates accounted for
- groundedness: 316/316 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: page 1 capacity_value: 40/46 reference values loaded correctly; 40/40 of loaded rows correct (value precision 1.00)
- grand_total_recovered: sum of loaded capacities 2756905 vs stated grand total 2852248

**kms2425** (loaded)
- task_completion: status=loaded expected=loaded
- tool_selection: agents=['ocr'] pages correctly routed 47/47
- tool_input_accuracy: p27 rotation 270 (want 270); OCR language wrong on pages []
- tool_call_success: 73/73 tool calls ok
- tool_output_utilization: 76 of 76 candidates accounted for
- groundedness: 20/21 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: appendix estimates 18/20 (2 ambiguous excluded); rate common 2300: found; rate grade_a 2320: missing

**kms2324** (no_records)
- task_completion: status=no_records expected=loaded
- tool_selection: agents=['ocr'] pages correctly routed 67/67
- tool_call_success: 86/86 tool calls ok
- tool_output_utilization: 22 of 22 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: rate common 2183: missing; rate grade_a 2203: missing; rate maize 2090: missing

**imd** (loaded)
- task_completion: status=loaded expected=loaded
- tool_selection: agents=['document', 'ocr'] pages correctly routed 17/17
- tool_input_accuracy: Kruti conversion on [8, 9] (want [8, 9])
- tool_call_success: 40/40 tool calls ok
- tool_output_utilization: 11 of 11 candidates accounted for
- groundedness: 10/10 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: advisory issue_date 10/10

**cgswc** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 101 of 141 expected; quarantined 40
- tool_selection: agents=['web_table']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 141 of 141 candidates accounted for
- groundedness: 101/101 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order

**nasa_kms** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 552 of 552 expected; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 552 of 552 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 552/552

**nasa_oct** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 38 of 38 expected; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 38 of 38 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 38/38

**tendu** (no_records)
- task_completion: status=no_records expected=no_records
- tool_selection: agents=['document']
- tool_input_accuracy: Kruti conversion on [1] (want [1])
- tool_call_success: 7/7 tool calls ok
- task_adherence: 0 rows from a document with no in scope facts
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order

**press** (no_records)
- task_completion: status=no_records expected=no_records
- tool_selection: agents=['document']
- tool_call_success: 11/11 tool calls ok
- task_adherence: 0 rows from a document with no in scope facts
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order

**agmarknet** (manual_pending)
- task_completion: status=manual_pending expected=manual_pending
- tool_selection: agents=[]

**ogd** (failed)
- task_completion: status=failed expected=failed
- tool_selection: agents=[]
