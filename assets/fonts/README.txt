YesBD2Round-Regular / SemiBold / ExtraLight（介面用的圓體，2026-12-22 起）

來源：Chiron GoRound TC（https://github.com/chiron-fonts/chiron-go-round-tc，取自
Google Fonts 的 ofl/chirongoroundtc），用 tools/build_round_font.py 取三種粗細、只留
用得到的字，並改名為「YES-BD2 Round」。授權：SIL Open Font License 1.1，見
OFL-ChironGoRound.txt。工具裡多了新的字，就要重新產生一次。
之後用 tools/hint_round_font.py 給 Regular 和 SemiBold 補上小字對齊（hinting）資料，字形
本身不變：原字型沒有這份資料，在 Windows 100%～150% 縮放下小字的橫筆會有粗有細。

Noto Sans TC / Noto Sans SC（可變字重版）

來源：Google Fonts（https://github.com/google/fonts 的 ofl/notosanstc、ofl/notosanssc），
檔案未修改，只把檔名的 [wght] 改成 -VF。授權：SIL Open Font License 1.1，見 OFL.txt。
繁體介面先用 Noto Sans TC，簡體介面先用 Noto Sans SC（Leo, 2026-10-05：MiSans 小字的橫筆太淡）。
