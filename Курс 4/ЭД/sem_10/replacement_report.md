# Подбор замен электронных компонентов

Создано: 2026-11-29T17:51:53+00:00
Проиндексировано PDF: 329; ошибок извлечения: 0.

## Метод

PDF индексируются в SQLite: метаданные документов, текст по страницам и FTS5-поиск. Файлы идентифицируются SHA-256, поэтому неизмененные документы повторно не извлекаются. Для этого варианта задан каталог исходных компонентов и проверенных правил распиновки. Кандидат проходит автоматическую проверку наличия datasheet и корпусных сведений; распиновка подтверждается цитатой и заданным правилом для пары компонентов. Совпадение корпуса и распиновки само по себе не доказывает совместимость всей схемы.

## Результаты

### Таблица замен

| Исходный компонент | Предложенная замена | Отличия / статус | Datasheet и страницы |
| --- | --- | --- | --- |
| LM2596-5.0 | LM2576-5.0 (условно) | 150 kHz → 52 kHz; 3 A и 5 V совпадают. Проверить силовую обвязку. | [ds_83c55055.pdf](datasheets/ds_83c55055.pdf), стр. 4; [ds_83c55055.pdf](datasheets/ds_83c55055.pdf), стр. 37; [ds_83c55055.pdf](datasheets/ds_83c55055.pdf), стр. 1; [ds_a2db7800.pdf](datasheets/ds_a2db7800.pdf), стр. 3; [ds_a2db7800.pdf](datasheets/ds_a2db7800.pdf), стр. 33; [ds_a2db7800.pdf](datasheets/ds_a2db7800.pdf), стр. 12 |
| LM317 | LM1086-ADJ (условно) | LM1086: dropout до 1.5 V при 1.5 A, вход до 29 V; выходной диапазон и конденсатор проверить относительно LM317. | [ds_afc11571.pdf](datasheets/ds_afc11571.pdf), стр. 5; [ds_afc11571.pdf](datasheets/ds_afc11571.pdf), стр. 1; [ds_e009390f.pdf](datasheets/ds_e009390f.pdf), стр. 1 |
| ULN2003A | Не подтверждена в базе | Замена не подтверждена: другой datasheet с тем же pinout не найден. | [ds_a7a80be2.pdf](datasheets/ds_a7a80be2.pdf), стр. 3; [ds_a7a80be2.pdf](datasheets/ds_a7a80be2.pdf), стр. 1 |
| ADL5542 | Не подтверждена в базе | ADL5541 указан как pin-compatible, но его усиление 15 dB вместо 20 dB; отдельного datasheet ADL5541 в базе нет. | [ds_1229e7c8.pdf](datasheets/ds_1229e7c8.pdf), стр. 7; [ds_1229e7c8.pdf](datasheets/ds_1229e7c8.pdf), стр. 1 |

### Подробные основания

### LM2596-5.0

- Требуемый корпус: **TO-263-5**
- Datasheet исходника: `ds_83c55055.pdf` — LM2596 SIMPLE SWITCHER® Power Converter 150-kHz 3-A Step-Down Voltage Regulator  datasheet (Rev. G).
- Корпус по извлеченному тексту: подтвержден; целевая распиновка: `VIN, OUTPUT, GND, FEEDBACK, ON/OFF`.
- Источник распиновки: стр. 4 — «ure 6-1. 5-Pin TO-220 NDH Package Top View Figure 6-2. 5-Pin TO-263 KTT Package Top View Table 6-1. Pin Functions PIN I/O DESCRIPTION NO. NAME 1 VIN I This is the positive input supply for the IC switching regulator. A suitable input bypass capacitor must be present at this pin to minimize voltage transients and to supply the sw».
- Источник корпуса: стр. 37 — «ion DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-168 HR -40 to 125 LM2596S -3.3 P+ LM2596S-5.0/NOPB Active Production DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-168 HR -40 to 125 LM2596S -5.0 P+ LM2596S-5.0/NOPB.B Active Production DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-».
- Datasheet исходника, параметр для сравнения: стр. 1 — «LM2596 SIMPLE SWITCHER® Power Converter 150-kHz 3-A Step-Down Voltage Regulator 1 Features • New product available: – LMR51430 4.5 to 36-V, 3-A, 500-kHz and 1.1- MHz synchronous converter • For faster time to market: – TLVM13630 3 to 36-V, 3-A, 200-kHz to 2.2-MHz power module • 3.3-V, 5-V, 12-V, and adjustable output versions • ».
- Кандидат: **LM2576-5.0** (`ds_a2db7800.pdf`), корпусный фильтр пройден.
- Совпадение выводов: `VIN, OUTPUT, GND, FEEDBACK, ON/OFF`; Условная замена: корпус и назначение выводов совпадают.
- Отличия и обязательная проверка: LM2576-5.0 имеет частоту переключения 52 kHz, тогда как LM2596-5.0 работает на 150 kHz. Номинальный ток до 3 A и фиксированный выход 5 V совпадают, но дроссель, диод и конденсаторы преобразователя нужно перепроверить для частоты 52 kHz.
- Проверка платы: До монтажа проверить входной диапазон, ток нагрузки, тепловой режим и устойчивость/пульсации существующей обвязки на частоте 52 kHz.
- Datasheet кандидата, выводы/совместимость: стр. 3 — «-263 Top View Figure 5-3. DDPAK/TO-263 (S) Package 5-Lead Surface-Mount Package Top View Table 5-1. Pin Functions PIN I/O(1) DESCRIPTION NO. NAME 1 VIN I Supply input pin to collector pin of high-side transistor. Connect to power supply and input bypass capacitors CIN. Path from VIN pin to high frequency bypass CIN and GND must ».
- Datasheet кандидата, корпус/исполнение: стр. 33 — «ion DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-168 HR -40 to 125 LM2576S -3.3 P+ LM2576S-5.0/NOPB Active Production DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-168 HR -40 to 125 LM2576S -5.0 P+ LM2576S-5.0/NOPB.B Active Production DDPAK/ TO-263 (KTT) | 5 45 | TUBE ROHS Exempt SN Level-3-245C-».
- Datasheet кандидата, отличающийся параметр: стр. 12 — «d for simple, optimum PCB layout. 7.2 Functional Block Diagram R1 1 k + – 1.23 V BAND-GAP REFERENCE 52 kHZ OSCILLATOR + – RESET THERMALSHUTDOWN CURRENTLIMIT Driver R2 4 1 Internal Rgulator ON/OFF 5 2 3 D1 COUT + CIN + Unregulated DC Input VIN Feedback VOUTOUTPUT L1 GND 3 Amp SwitchComparator Fixed Gain Error Amp ON/OFF L O A D 3».

### LM317

- Требуемый корпус: **TO-220-3**
- Datasheet исходника: `ds_afc11571.pdf` — LM317 3-Pin Adjustable Regulator datasheet (Rev. Z).
- Корпус по извлеченному тексту: подтвержден; целевая распиновка: `ADJ, OUTPUT, INPUT`.
- Источник распиновки: стр. 5 — «5 Pin Configuration and Functions 1 2 3 ADJUST OUTPUT INPUT OUTPUT 4 Figure 5-1. DCY Package, 4-Pin SOT-223 (Top View) 3 2 1 INPUT OUTPUT ADJUST OUTPUT Figure 5-2. KCS or KCT Package, 3-Pin TO-220 (Top View), Legacy Chip 3 2 1 INPUT OUTPUT ADJUST OUTPUT Figure 5-3. KTT Package, 3-Pin TO-263 (Top View) Pin Functions, Metal Can Pa».
- Источник корпуса: стр. 1 — « 120Hz for CADJ = 10μF (new chip) • Packages: – 4-pin, SOT-223 (DCY) – 3-pin, TO-263 (KTT) – 3-pin, TO-220 (KCS, KCT), legacy chip 2 Applications • Multifunction printers • AC drive power stage modules • Electricity meters • Servo drive control modules • Merchant network and server PSU VIN VOUT ADJ GND C1* 0.1  F R1 240  R2 5k».
- Datasheet исходника, параметр для сравнения: стр. 1 — «djustable Regulator 1 Features • Output voltage range: – Adjustable: 1.25V to 37V • Output current: 1.5A • Line regulation: 0.01%/V (typ) • Load regulation: 0.1% (typ) • Internal short-circuit current limiting • Thermal overload protection • Output safe-area compensation (new chip) • PSRR: 80dB at 120Hz for CADJ = 10μF (new chip».
- Кандидат: **LM1086-ADJ** (`ds_e009390f.pdf`), корпусный фильтр пройден.
- Совпадение выводов: `ADJ, OUTPUT, INPUT`; Условная замена: производитель прямо указывает тот же pin-out.
- Отличия и обязательная проверка: LM1086-ADJ — LDO с падением напряжения до 1.5 V при 1.5 A; datasheet указывает максимальное входное напряжение до 29 V и стабильность с выходным керамическим конденсатором с ESR. LM317 заявлен для регулировки 1.25–37 V, поэтому верхний диапазон нужно сверить.
- Проверка платы: Сверить минимальный запас вход-выход, выходную емкость/ESR, ток нагрузки и тепловой режим. Если на плате нет требуемого конденсатора, без изменения платы замена не подтверждена.
- Datasheet кандидата, выводы/совместимость: стр. 1 — « LM1086 is a regulator with a maximum dropout of 1.5 V at 1.5 A of load current. The device has the same pin-out as TI's industry standard LM317. Two resistors are required to set the output voltage of the adjustable output voltage version of the LM1086. Fixed output voltage versions integrate the adjust resistors. Typically, no».
- Datasheet кандидата, корпус/исполнение: стр. 1 — «TO-220 TO-263 WSON Pin 1. Adjustment/Ground 2. Output 3. Input Tab is Output 1 1 1 2 3 2 3 Product Folder Order Now T echnical Documents Tools & Software Support & Community An IMPORTANT NOTICE at the end of this data sheet addresses availability, warranty, changes, use in safety-critical applications, intellectual property matt».
- Datasheet кандидата, требование к выходному конденсатору: стр. 1 — «.1% (Typical) • Maximum Input Voltage up to 29V • Minimum Adjustable Output Voltage Down to 1.25V • Stable with Ceramic Output Capacitor with ESR • Temperature Range : -40°C to 125°C 2 Applications • High-Efficiency Linear Regulators • Battery Chargers • Post Regulation for Switching Supplies • Constant Current Regulators • Micr».
- Datasheet кандидата, отличающийся параметр: стр. 1 — «ers Supplies • Fire Alarm Control 3 Description The LM1086 is a regulator with a maximum dropout of 1.5 V at 1.5 A of load current. The device has the same pin-out as TI's industry standard LM317. Two resistors are required to set the output voltage of the adjustable output voltage version of the LM1086. Fixed output voltage ver».

### ULN2003A

- Требуемый корпус: **SOIC-16**
- Datasheet исходника: `ds_a7a80be2.pdf` — ULN200x, ULQ200x High-Voltage, High-Current Darlington Transistor Arrays datasheet (Rev. T).
- Корпус по извлеченному тексту: подтвержден; целевая распиновка: `7 входов, 7 выходов Дарлингтона, COM и GND`.
- Источник распиновки: стр. 3 — «4 Pin Configuration and Functions 1B 1 16 2B 2 15 3B 3 14 4B 4 13 5B 5 12 6B 6 11 7B 7 10 E 8 9 1C 2C 3C 4C 5C 6C 7C COM Figure 4-1. D, N, NS, and PW Package 16-Pin SOIC, PDIP, SO, and TSSOP Top View Table 4-1. Pin Functions PIN I/O(1) DESCRIPTION NAME NO. 1B 1 I Channel 1 through 7 Darlington base input 2B 2 3B 3 4B 4 5B 5 6B 6».
- Источник корпуса: стр. 1 — «IP (16) 19.30mm × 6.35mm ULN200xANS SOP (16) 10.30mm × 5.30mm ULN200xAPW TSSOP (16) 5.00mm × 4.40mm ULN2003ADYY SOT (16) 4.20mm × 2.00mm (1) For all available packages, see the orderable addendum at the end of the data sheet. (2) The package size (length × width) is a nominal value and includes pins, where applicable. 7C 6C 5C 4».
- **Решение:** Безопасная замена в этой базе не найдена.
- Основание: В датасете есть семейство ULN200x, но нет даташита независимой совместимой сборки с подтвержденными SOIC-16, 7 каналами и тем же назначением выводов. Обозначение семейства в исходном datasheet не подтверждает наличие альтернативного производителя или иной совместимой модели в предоставленной базе.

## Дополнительная позиция

### ADL5542

- Требуемый корпус: **LFCSP-8**
- Datasheet исходника: `ds_1229e7c8.pdf` — ADL5542 (Rev. C).
- Корпус по извлеченному тексту: подтвержден; целевая распиновка: `ВЧ вход/выход и отдельные выводы питания/земли`.
- Источник распиновки: стр. 7 — «Data Sheet ADL5542 PIN CONFIGURATION AND FUNCTION DESCRIPTIONS 06879-002 3GND 4CB 1RFIN NOTES 1. EXPOSED PADDLE. INTERNALLY CONNECTED TO GND. SOLDER TO A LOW IMPEDANCE GROUND PLANE. 2GND 6 GND 5 VPOS 8 RFOUT 7 GNDADL5542 TOP VIEW (Not to Scale) Figure 2. Pin Configuration Table 4. Pin Function Descriptions Pin No. Mnemonic Descr».
- Источник корпуса: стр. 1 — «ression: 20.6 dB at 900 MHz Noise figure of 3 dB at 900 MHz Single 5 V power supply Small footprint 8-lead LFCSP Pin compatible with 15 dB gain ADL5541 1 kV ESD (Class 1C) FUNCTIONAL BLOCK DIAGRAM GND GND RFIN RFOUT GND GND CB VPOS INPUT MATCH OUTPUT MATCH BIAS CONTROL 06879-001 ADL5542 1 2 3 4 8 7 6 5 Figure 1. GENERAL DESCRIPT».
- Datasheet исходника, параметр для сравнения: стр. 1 — «3 dB at 900 MHz Single 5 V power supply Small footprint 8-lead LFCSP Pin compatible with 15 dB gain ADL5541 1 kV ESD (Class 1C) FUNCTIONAL BLOCK DIAGRAM GND GND RFIN RFOUT GND GND CB VPOS INPUT MATCH OUTPUT MATCH BIAS CONTROL 06879-001 ADL5542 1 2 3 4 8 7 6 5 Figure 1. GENERAL DESCRIPTION The ADL5542 is a broadband 20 dB linear ».
- **Решение:** Дополнительная позиция: совместимая замена в базе не найдена.
- Основание: На стр. 1 datasheet указан pin-compatible ADL5541 с усилением 15 dB вместо 20 dB у ADL5542, но отдельного datasheet ADL5541 в базе нет. Поэтому нельзя проверить частотные/электрические пределы кандидата и допустимость потери 5 dB усиления; для ВЧ-узла этого недостаточно.
- Проверка базы: datasheet ADL5541 полнотекстовым поиском не найден.

## Надежность и ограничения

- Надежно: имя файла и номер страницы сохраняются вместе с извлеченным текстом; все приведенные цитаты адресуют конкретный PDF и страницу.
- Ограниченно надежно: распознавание зависит от текстового слоя PDF. Сканированные страницы и таблицы со сложной версткой требуют OCR/ручной проверки.
- Правила совместимости фиксируют проверенные модели и распиновки для этого задания; они не заменяют расчет режима платы, проверку температур и проверку рекомендуемой обвязки производителя.
- Отсутствие кандидата означает только отсутствие подтвержденной замены в этой базе, а не отсутствие совместимых деталей на рынке.
