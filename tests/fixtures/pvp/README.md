# PVP recognition fixtures

`recent_pvp_home_fhd.png` is a privacy-minimized 1920×1080 regression frame
derived from the 2026-08-12 live home capture. Only the exact recent-cartridge
template bounding box `(1659, 935, 94, 82)` is retained; every other pixel is
black. It verifies the real rendered PVP cover rather than a synthetic copy of
the template asset.

`pvp_hub_top_bar_shifted_fhd.png` (BUG-20260905-08, RPT-20260905-195025) is the
same kind of strip-only canvas for the live PVP-hub top bar whose whole bar sat
about 4 px higher than calibration. Only the medal-template search strip
`(793, 29, 340, 55)` is retained.

`home_bright_skin_cues_fhd.png` (2026-10-12 player report, v0.1.24) is a
player's 主页 with a bright angel skin, rebuilt from the 问题摘要 screenshot.
Only the 主页 checks' boxes are kept: the left icon column
`(110, 165, 430, 155)`, the 抽抽乐 label `(110, 993, 95, 54)` and the medal
strip `(793, 29, 340, 55)`, where a soft glow passed as the medal once its
contrast was stretched up to the template's.

## server_disconnect_6_over_home_1440.jpg

The game's 「與伺服器連接中斷。重新開始遊戲 (-6)」 notice over a dimmed 主页.
Live, 2560x1440 繁中 client, 2026-11-06 16:17 (the same account was logged in
on another PC). The account name and avatar are blurred.

## stage_offscreen_bar_2k_1080.jpg, hub_tap_w_*_2k_960.jpg

镜中之战 hub on the 2K PC 桌面分身 (繁中 client, 2026-11-18 keyboard-walk test).
`stage_offscreen_bar_2k_1080.jpg`: the character at the bar after walking off;
the stage is below the bottom-left corner, only its red ✕ at the edge, and a
cut piece of the bar's carpet has the stage's shape.  `hub_tap_w_before/after`
(960x540): one 0.08 s W tap, the scene moved ~38 px while the HUD stood still.
Other players' names in the battle log are blurred.

## auto_battle_dialog_background_on_tw_1080.png

镜中之战 自动战斗 dialog after the 2026-12-05 game update (背景模式 row),
from Leo's 4K 繁中 screenshot (3840x2160) scaled to 1920x1080. Only the dialog
is kept (everything else black). 仅使用免费血之雞尾酒 is off (now top right of
the title row), 戰鬥自動跳過 greyed off, 背景模式 on.

## auto_battle_dialog_cost_one_issue148_1080.png

YES-BD2 #148 (v0.5.55, 1920x1080 简中, 2026-12-17): the 自动战斗 dialog cut
from the player's 回报 frame (x 555-1365, y 215-865), 1倍, 「战斗开始 🍹 1」.
The tool read only 「战斗开始」 at 1x and 2x; tests paste it back at that spot
on a black 1920x1080 frame.

## auto_battle_dialog_season_settling_issue164_1080.jpg
YES-BD2 #164 (v0.5.63 3840x2160 简中, Monday 2026-12-21 02:18 UTC+8): the
player's 回报 frame (saved 1920x1080) after 战斗开始 was pressed twice and
nothing started, during season settlement.  The top-left season line reads
「第168赛季 ›」 with no 「还剩…」 time (a running season reads 「第168赛季 ›
还剩1天」).  Not in pages.json: the pre-battle dialog is not a page class.

## stage_loading_issue189_1080.jpg
YES-BD2 #189 (v0.6.7 1920x1080 简中 桌面分身, 2026-12-25 20:48): the black
loading screen between stepping onto the stage and the pre-battle page
(24-70 s on that PC), which the walk took for "no stage in view".

## stage_right_english_issue190_1080.jpg
YES-BD2 #190 (v0.6.10 1920x1080 English client, 2026-12-27 12:27): the hub as
it opened, the stage right of the middle at (1170, 471) with its ✕ at
(1152, 345).  The stage picture was only looked for left of x 1090 and was not
found; clicks on the floor do not walk this player's character.

## stage_clone_1227/
Three hub pictures of the 4K clone (简中, 2026-12-27, half size, names cut) from
the live test for #190: `marker_covered` (the party stands in front of the ✕),
`under_arrow_pad` (the stage lies under the on-screen arrow pad), `at_the_bar`
(no stage in view, a piece of the red carpet has its shape).
