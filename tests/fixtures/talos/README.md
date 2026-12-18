# 塔洛斯战术教材 fixtures

2K PC (2560x1440), 2026-10-28, scaled to 1080p; only the read regions kept.

| file | screen |
| --- | --- |
| `list_2k_cleared_1_2_3.png` | the stage list with stages 1-3 crossed out (the nine tiles, the title top left, 任务 bottom left) |
| `list_2k_cleared_1_2_3_4_6.png` | the stage list with 1-4 and 6 crossed out, 5 not (tile by tile, not a count) |
| `pause_menu_leo_4k_as_1080.jpg` | Leo's 4K PC 2026-10-28 16:02 (2560x1440 → 1080p, whole screen): the battle's 暂停 menu (技能过场动画 choices with 关闭, the volumes, 离开 / 重新挑战 / 点击继续) |
| `list_4x4_1080_cleared_1_2_3_4.png` | 2026-11-19 period (sixteen stages): a 1080p guide video frame of the whole game window, stages 1-4 crossed out; only the title with 「活动 还剩27天」 and the 4x4 list kept (the video's watermark and captions blacked out) |
| `gamekee_season9_charts.json` | GameKee 阵容模拟器 charts 2300-2308 (data of `/v1/userBattleTemp/detail?id=N`, content parsed), the nine stages of the 10-22 period from https://www.gamekee.com/zsca2/697611.html, for tools/talos_gamekee.py |
| `gamekee_season10_charts.json` | the sixteen charts of the 2026-11-19 period (2318-2333, 第十赛季攻略), cut to what tools/talos_gamekee.py reads (names, actions, costumes, the list, the note); the notes write bursts in new ways (「小狗（3号位）开3级爆发」, 「奥利维耶3级爆发」, 「开神ut 3级爆发」, 「拉菲娜2级，莱维娅1级」) |
| `pause_menu_tw_4k_as_1080.jpg` | Leo's 4K PC 2026-11-19 22:13, 繁中 client (2560x1440 → 1080p): the battle's 暫停 menu; the button is 「繼續」 (no 點擊) and the setting 「技能詮釋動畫」 with its 「關閉」 |
| `leave_confirm_tw_4k_720p_as_1080.jpg` | same run 22:11:48 (a 1280x720 sample, enlarged): 離開 → 「確定要停止當前戰鬥嗎？」 取消 / 確認 over the 暫停 menu |
| `battle_ready_tw_4k_720p_as_1080.jpg` | same run 22:11:44 (1280x720 sample, enlarged): stage 1 BATTLE READY, a normal fight start (no auto battle words) |
| `s13_t3_hold_pan_before_2k_clone_540p.jpg`, `s13_t3_hold_pan_after_2k_clone_540p.jpg` | 2K PC 桌面分身 (繁中) 2026-11-20 12:28:41 / 12:28:43, recording at 960x540: stage 13 T3 top-down right after 切换视角, then after the first cell hold, which moved the whole view two cells up-left (no drag sent) |
| `s13_t3_drag_before_2k_clone.jpg`, `s13_t3_drag_after_2k_clone.jpg` | same clone 12:29:36 / 12:29:37 (1080p): stage 13 T3 before and after 席比雅 was dragged two rows down; the view did not move |
| `turn1_player_2551x1556_tip.jpg`, `turn1_player_2551x1556_notip.jpg` | a player's PC 2026-12-07 (YES-BD2 v0.5.20, 简中, 150%), the game window's client area cut from their two screenshots: a stage's planning screen at TURN 1 with the TIP line at the top, then after the TIP was closed (「« TURN.1 »」 shows in the middle). The dot of 「TURN.」 on the BATTLE pill is 4x3 px in the reader's crop (area 12), under the old 15 px cut: 「读不到回合数」 on both |
| `s7_t1_after_drag_1080_grid_only.jpg` | Leo's 4K PC 桌面分身, game window 1920x1080, 2026-12-18 19:28:42: stage 7 T1 top-down right after a drag, only the grid search room (360-940, 220-820) kept, the rest black. Units stand on the top row; the grid was read one row low (top 499 instead of 400, the last row on the bare floor), so it seemed the drag had moved the view |
