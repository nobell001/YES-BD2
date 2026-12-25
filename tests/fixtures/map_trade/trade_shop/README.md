# Trade shop recognition fixtures

These masked fixtures come from the user-provided 2026-08-12 trade recording.
Only the production relative shop item/status ROI is retained. Its 1920x1080
reference bounds `(360, 140)-(1620, 510)` scale to `(270, 105)-(1215, 383)`
in the recorded 1440x810 game client; every other pixel is black. Account,
desktop, notification, and Codex UI regions are excluded.

| Fixture | Source time | Expected `soled-out.png` result |
| --- | ---: | --- |
| `before_purchase.png` | 42.0s | Rejected before the purchase result appears. |
| `after_purchase.png` | 43.0s | Accepted after the sold-out labels appear. |
| `sell_page.png` | 61.5s | Rejected after switching to the sell page. |

`sale_120_markers_fhd.png` is a privacy-minimized 2026-08-16 live sell-page
frame. Only three exact `52x14` rendered `↑120%` marker ROIs at
`(493,563)`, `(825,563)`, and `(1157,563)` are retained; every other pixel is
black. It regression-tests the real marker rendering without retaining the
shop page, account information, or surrounding game state.

The source recording was supplied by the repository owner for diagnosing and
regression-testing this automation flow.

`price_list_owned_only_leo_2k_as_1080.jpg` is Leo's 2560x1440 upload of the
出售 page with the 价目表 open (仅显示已拥有的道具 ticked), resized to
1920x1080.  The account's gold total and status at the top right are blacked
out.  tests/test_page_lookalikes.py checks that the 价目表 title read says yes
on it and on no other page, because 跑商 presses its ✕ again, then Esc, only
while that title reads.

`no_favorites_fhd.png` is a privacy-minimized 2026-10-25 player frame
(v0.2.13 问题摘要, 1920x1080 shop page with nothing favourited). Only the
fifteen star ROIs around `SHOP_FAVORITE_POINTS` are retained; every other
pixel is black. Slots 1-7 read gray: the buy stops with the reason instead of
pressing the fixed 确认.

`bought_page_player_1080_v0227.jpg` is the game picture from a player's
v0.2.27 问题摘要 (2026-11-02, 1920x1080 fullscreen at 125%): the discount
shop's 购买 page after 一键购买全部收藏, everything 售罄.  It is the summary's
own downscaled copy (1488x836); the gold total and status at the top right
are blacked out.  The shop's back pill stayed pressed-and-ignored on this
page for 13 s; tests/test_page_lookalikes.py checks that classify_trade reads
it as SHOP, the screen 跑商 presses its back once more, then Esc, on.

`sell_page_back_dead_player_1080_v046.jpg` is the game picture from a
player's v0.4.6 问题摘要 (2026-11-20, 简中, 1920x1080 windowed at 125%, no
桌面分身): the 出售 page of 泰瑞丝's shop, 剧情游戏卡1 picked.  It is the
summary's own downscaled copy (1488x836); the gold total and status at the
top right are blacked out.  The shop's back pill, 补按 and Esc changed nothing
on this page for 41 minutes; tests/test_page_lookalikes.py checks that
classify_trade reads it as SHOP, and tests/test_trade_shop_back_dead_loop.py
that the same presses are no longer repeated on it.

`shop_list_char13_17_tw_2k_clone_sel13.png` and
`shop_list_char13_17_cn_2k_clone_sel17.png` are Leo's 2K clone 出售 page
(2026-12-17 01:05-01:16 Taipei, 1920x1080, 繁中 and 简中 client), list
scrolled to the bottom with 角色游戏卡13 (繁中) / 17 (简中) selected.  Only the
cartridge list (x < 560) is kept; everything right of it is black.  The
event_cartridge_0{1,2,3,5,7} crops were cut from these frames' sources
(diag/trade-e-cartridges-1216 @ba97277); tests/test_trade_event_cartridge_crops_1216.py
checks the 13-17 rows are confirmed and only the selected one reads selected.

`buy_page_gold_en_2k_1.png` and `buy_page_gold_en_2k_2.png` are the top right
of the 购买 page on Leo's 2K clone (2026-12-24, English client, 1920x1080),
behind the 一键购买 confirm dialog; everything else is black.  Without the %
button of the 出售 page the gold count stands further right
(tests/test_trade_gold_1224.py).
