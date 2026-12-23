# Unseen document test

Run `8560b372-5bbc-487e-b5bd-48aeeea719a4`, model `mlx-community/Llama-3.2-3B-Instruct-4bit + models/adapters/cg-agri-extract-v1`, 87.7 s total. Documents never seen by the pipeline, the eval set or the training set (`config/unseen_docs.yaml`). Every loaded row below is to be ticked against the page image.

## MSP for Kharif crops, KMS 2026-27 (DES, Ministry of Agriculture)

- Language: en; status **loaded**; agents ['ocr']; model calls 0; OCR pages 1; 0.0 s
- Router: per page text layer probe: no_text_layer=1
- Rows loaded **3**, quarantined 14; expected facts found **3/3**

| ✓ | table | page | district | commodity | kms / date | value | unit | evidence |
|---|---|---|---|---|---|---|---|---|
| ☐ | procurement | 1 | CG-ALL | paddy | 2026-27 | 2441.0 | per_quintal | Paddy / Common / 2441 |
| ☐ | procurement | 1 | CG-ALL | paddy | 2026-27 | 2461.0 | per_quintal | Grade 'A' / 2461 |
| ☐ | procurement | 1 | CG-ALL | maize | 2026-27 | 2410.0 | per_quintal | Maize / 2410 |

Quarantined by reason: commodity_out_of_scope_or_unresolved ×14

## खरीफ विपणन वर्ष 2024-25 कस्टम मिलिंग नीति (FCS custom milling policy)

- Language: hi; status **loaded**; agents ['ocr']; model calls 12; OCR pages 46; 60.9 s
- Router: per page text layer probe: no_text_layer=46
- Rows loaded **20**, quarantined 12

| ✓ | table | page | district | commodity | kms / date | value | unit | evidence |
|---|---|---|---|---|---|---|---|---|
| ☐ | procurement | 45 | CG-BST | paddy | 2024-25 | 270742.0 | metric_tonne | हर / बस्तर / 270742 / 57672 / 150000 / रायपुर / दुर्ग धमतरी एवं अन्य मैदानी जिले / 50000 / |
| ☐ | procurement | 45 | CG-BIJ | paddy | 2024-25 | 112096.0 | metric_tonne | 2 / बीजापुर / 112096 / 3200. / 9000 / बस्तर एवं अन्य मैदानी. जिले / 50000 / 59000 / 0 |
| ☐ | procurement | 45 | CG-DAN | paddy | 2024-25 | 30493.0 | metric_tonne | 3 / दन्तेदाड़ा / 30493 / 4400 / 11500 / बस्तर एवं अन्य मैदानीं जिले / 5000 / 16500 / 0 |
| ☐ | procurement | 45 | CG-KAN | paddy | 2024-25 | 544224.0 | metric_tonne | 4 / कांकेर / 544224 / 90200 / 277318 / धमतरी —75000 रायपुर 65000 "wa दुर्ग 30000, / 170000 |
| ☐ | procurement | 45 | CG-KON | paddy | 2024-25 | 306790.0 | metric_tonne | 5 / . कॉडागांव / 306790 / 49600 / 148000 / घमतरी / 100000 / 248000 / 0 |
| ☐ | procurement | 45 | CG-NAR | paddy | 2024-25 | 32317.0 | metric_tonne | 6 / नारायणपुर / . 32317 / 4392 / 15000 / धमतरी ' / रायपुर / 10000 / 25000 / 0 |
| ☐ | procurement | 45 | CG-SUK | paddy | 2024-25 | 81040.0 | metric_tonne | 7 / सुकमा / 81040 / 7728 / 33000 / बस्तर एवं अन्य मैदानी जिले / 25000 / 58000 / 0 |
| ☐ | procurement | 45 | CG-BIL | paddy | 2024-25 | 780348.0 | metric_tonne | 8 / बिलासपुर / 780348 / 262656 / 600000 / 0 / 609000 / 180348 |
| ☐ | procurement | 45 | CG-GPM | paddy | 2024-25 | 130249.0 | metric_tonne | 9 / गोरेलापेडडामरवाही / 130249 / 49784 / 130249 / 0 / 130249 / पे |
| ☐ | procurement | 45 | CG-JAN | paddy | 2024-25 | 707437.0 | metric_tonne | 0 / जांजगीरचाम्पा / 707437 / 226764 / 707437 / 0 / 707437 / 0 |
| ☐ | procurement | 45 | CG-KOR | paddy | 2024-25 | 316567.0 | metric_tonne | il / कोरबा / 316567 / 134732 / 310567 / ह पे / 316567 / 0 |
| ☐ | procurement | 45 | CG-MUN | paddy | 2024-25 | 616735.0 | metric_tonne | 2 / मुगेदों / 616735 / 82824 / ⁇3309060./330960./30000 / विलासपुर-20000 कोरबा-30000 / ⁇150 |
| ☐ | procurement | 45 | CG-RGH | paddy | 2024-25 | 595263.0 | metric_tonne | 3 / रायगंद / 595263 / 188068 / 450900 / 0 / 450000 / ⁇145263/145265/145268 |
| ☐ | procurement | 45 | CG-SKT | paddy | 2024-25 | 571318.0 | metric_tonne | 4 / सकती / 571318 / 192800 / 571318 / 0 / ⁇571318/71318/ / ‘ 0 |
| ☐ | procurement | 45 | CG-SBL | paddy | 2024-25 | 517943.0 | metric_tonne | (5 / रारंगटदिलाईगढ़ / 517943 / 170272 / ⁇537943/517943/7 / 0 / 517943 / Oo .. / |
| ☐ | procurement | 45 | CG-BAL | paddy | 2024-25 | 326617.0 | metric_tonne | 16 / बाज़ोद / 326617 / 156928 / 600060 / घमतरी-25000 दुर्ग 25000 / 50000 / 650000, / 17661 |
| ☐ | procurement | 45 | CG-BEM | paddy | 2024-25 | 1031939.0 | metric_tonne | श्र / बेमेतरा : / 1031939 / 151608 / 450000 / 200000 / 650000 / 50000 |
| ☐ | procurement | 45 | CG-RJN | paddy | 2024-25 | 773756.0 | metric_tonne | 20 / राजनांदगीव / ⁇7713756/3156/ / 158560 / 450000 / a 60000 / 60000 / धमतरी —30000 / / 15 |
| ☐ | procurement | 45 | CG-KCG | paddy | 2024-25 | 426350.0 | metric_tonne | ai / खैरागढ़छुईडदानगण्डई / 426350 / 28992 / 120000 / रायपुर--40000 5 दुर्ग-30000 'राजनांदग |
| ☐ | procurement | 45 | CG-MMC | paddy | 2024-25 | 239787.0 | metric_tonne | ⁇22// / मोहलामानपुरअ,चौकी / 239787 / 15104 / 51000 / दुर्ग-45000 राजनांद्गांव--4 5000 रायप |

Quarantined by reason: no_measure:quantity_rate_or_centres ×3; commodity_out_of_scope_or_unresolved;no_ ×3; required_field_missing:district;required ×1; required_field_missing:district;commodit ×1; required_field_missing:district ×1; district_unresolved:too_short:0.0 ×1; district_unresolved:below_threshold:57.1 ×1; commodity_out_of_scope_or_unresolved ×1

## मौसम की प्रेस विज्ञप्ति, मौसम विज्ञान केंद्र रायपुर (IMD Raipur weather press release)

- Language: mixed; status **no_records**; agents ['document']; model calls 2; OCR pages 0; 5.0 s
- Router: per page text layer probe: unicode_text=4
- Rows loaded **0**, quarantined 0

## छत्तीसगढ़ हर्बल्स उत्पाद वितरण नीति (CGMFP Herbals distribution policy)

- Language: hi; status **no_records**; agents ['ocr']; model calls 9; OCR pages 20; 21.8 s
- Router: per page text layer probe: no_text_layer=20
- Rows loaded **0**, quarantined 0

**Expected in-scope facts found: 3/3**
