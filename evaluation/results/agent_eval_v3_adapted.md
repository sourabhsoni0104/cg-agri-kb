# Agent evaluation: v3_adapted

Run `beaa884b-70b7-4899-bc0b-847a72567b28`, model `mlx-community/Llama-3.2-3B-Instruct-4bit + models/adapters/cg-agri-extract-v1`, 14/16 inputs completed without manual intervention, 777.3 s.

| case | agent group | task_completion | record_coverage | tool_selection | tool_input_accuracy | tool_call_success | tool_output_utilization | task_adherence | groundedness | trajectory_superset | trajectory_order | value_accuracy | table_f1 | grand_total_recovered |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| godown | ocr / scanned Hindi table | 1.00 | 0.97 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 0.87 | – | 0.97 |
| kms2425 | ocr / scanned Hindi policy (+ model) | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – | 0.97 | 1.00 | 1.00 | 1.00 | 1.00 | – |
| kms2324 | ocr / scanned Hindi policy (+ model) | 1.00 | – | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | – |
| imd | document + ocr / mixed digital Hindi bulletin (+ model) | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | 1.00 | – | – |
| cgswc | web_table / HTML | 1.00 | 0.72 | 1.00 | – | 1.00 | 1.00 | – | 1.00 | 1.00 | 1.00 | – | – | – |
| nasa_kms | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_oct | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_kharif23 | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_kms2324 | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_kharif24 | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_kms2425_all | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| nasa_autumn26 | structured_data / API | 1.00 | 1.00 | 1.00 | – | 1.00 | 1.00 | – | – | 1.00 | 1.00 | 1.00 | – | – |
| tendu | document / Kruti Dev gazette | 1.00 | – | 1.00 | 1.00 | 1.00 | – | 1.00 | – | 1.00 | 1.00 | – | – | – |
| press | document / negative control | 1.00 | – | 1.00 | – | 1.00 | – | 1.00 | – | 1.00 | 1.00 | – | – | – |
| agmarknet | collector / CAPTCHA gated | 1.00 | – | 1.00 | – | – | – | – | – | – | – | – | – | – |
| ogd | collector / key gated | 1.00 | – | 1.00 | – | – | – | – | – | – | – | – | – | – |

## By agent group (mean of applicable evaluators)

- **ocr / scanned Hindi table**: task_completion 1.00, record_coverage 0.97, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 0.87, grand_total_recovered 0.97
- **ocr / scanned Hindi policy (+ model)**: task_completion 1.00, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 0.99, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 1.00, table_f1 1.00
- **document + ocr / mixed digital Hindi bulletin (+ model)**: task_completion 1.00, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 1.00
- **web_table / HTML**: task_completion 1.00, record_coverage 0.72, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, groundedness 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **structured_data / API**: task_completion 1.00, record_coverage 1.00, tool_selection 1.00, tool_call_success 1.00, tool_output_utilization 1.00, trajectory_superset 1.00, trajectory_order 1.00, value_accuracy 1.00
- **document / Kruti Dev gazette**: task_completion 1.00, tool_selection 1.00, tool_input_accuracy 1.00, tool_call_success 1.00, task_adherence 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **document / negative control**: task_completion 1.00, tool_selection 1.00, tool_call_success 1.00, task_adherence 1.00, trajectory_superset 1.00, trajectory_order 1.00
- **collector / CAPTCHA gated**: task_completion 1.00, tool_selection 1.00
- **collector / key gated**: task_completion 1.00, tool_selection 1.00

## Whole workflow

- task_completion: 1.000
- record_coverage: 0.965
- tool_selection: 1.000
- tool_call_success: 1.000
- tool_output_utilization: 1.000
- groundedness: 0.994
- trajectory_superset: 1.000
- trajectory_order: 1.000
- value_accuracy: 0.988
- grand_total_recovered: 0.967
- tool_input_accuracy: 1.000
- table_f1: 1.000
- task_adherence: 1.000

## Evaluator comments

**godown** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 316 of 325 expected, 0 already present as identical duplicates; quarantined 11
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
- tool_call_success: 70/70 tool calls ok
- tool_output_utilization: 43 of 43 candidates accounted for
- groundedness: 35/36 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: appendix estimates 2024-25: 33/33 correct, 33 district rows loaded; rate common 2300: found; rate grade_a 2320: found
- table_f1: precision 1.000, recall 1.000; 2024-25: 33/33 correct, 33 loaded, loaded sum 16,000,000 vs printed 16,000,000

**kms2324** (loaded)
- task_completion: status=loaded expected=loaded
- tool_selection: agents=['ocr'] pages correctly routed 67/67
- tool_call_success: 85/85 tool calls ok
- tool_output_utilization: 45 of 45 candidates accounted for
- groundedness: 37/37 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: appendix estimates 2023-24: 33/33 correct, 33 district rows loaded; rate common 2183: found; rate grade_a 2203: found; rate maize 2090: found
- table_f1: precision 1.000, recall 1.000; 2023-24: 33/33 correct, 33 loaded, loaded sum 13,000,370 vs printed 13,000,369

**imd** (loaded)
- task_completion: status=loaded expected=loaded
- tool_selection: agents=['document', 'ocr'] pages correctly routed 14/14
- tool_input_accuracy: Kruti conversion on [5, 6] (want [5, 6])
- tool_call_success: 28/28 tool calls ok
- tool_output_utilization: 3 of 3 candidates accounted for
- groundedness: 15/15 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: advisory issue_date 15/15

**cgswc** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 101 of 141 expected, 0 already present as identical duplicates; quarantined 40
- tool_selection: agents=['web_table']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 141 of 141 candidates accounted for
- groundedness: 101/101 rows: every number found in its evidence span
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order

**nasa_kms** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 552 of 552 expected, 0 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 552 of 552 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 552/552

**nasa_oct** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 38 of 38 expected, 0 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 38 of 38 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 38/38

**nasa_kharif23** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 5049 of 5049 expected, 0 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 5049 of 5049 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 5049/5049

**nasa_kms2324** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 3036 of 3036 expected, 0 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 3036 of 3036 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 3036/3036

**nasa_kharif24** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 5049 of 5049 expected, 0 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 5049 of 5049 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 5049/5049

**nasa_kms2425_all** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 2484 of 3036 expected, 552 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 3036 of 3036 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 2484/2484

**nasa_autumn26** (loaded)
- task_completion: status=loaded expected=loaded
- record_coverage: loaded 1645 of 1683 expected, 38 already present as identical duplicates; quarantined 0
- tool_selection: agents=['structured_data']
- tool_call_success: 4/4 tool calls ok
- tool_output_utilization: 1683 of 1683 candidates accounted for
- trajectory_superset: all reference tools called
- trajectory_order: reference tools in order
- value_accuracy: weather rows equal to the API CSV: 1645/1645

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
