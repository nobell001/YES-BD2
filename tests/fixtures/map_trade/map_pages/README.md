# Map page mode fixtures

These 1920x1080 PNGs are client-area crops derived from the three user-provided
map screenshots captured on 2026-08-13. The 32px Windows title bar and 1px side
borders were removed. Every unrelated region was blacked out; only the visual
signals needed by the map-page detector remain.

- `direct.png`: interaction-button direct teleport page.
- `generate.png`: skill-opened generation teleport page.
- `sandbox_large.png`: upper-left-button sandbox large map.

Expected modes are mutually exclusive: `direct_teleport`,
`generate_teleport`, and `sandbox_large_map` respectively.

Player frames (YES-BD2 #24, 2026-10-13, 1080p): cut from the game picture in
the tool's 问题摘要 and scaled back to 1920x1080, so they are softer than a
capture. No account details are on them.

- `snow_large_map_player_fhd.jpg`: sandbox large map on snow (华特波尔雪山);
  both page arrows miss their templates.
- `auto_move_dialog_player_fhd.jpg`: sandbox large map (雷瓦汀基地) under the
  game's 自动移动 dialog 「是否自动移动前往所选目的地？」.
- `hunting_ground_map_player_fhd.jpg`: sandbox large map of a chapter's hunting
  ground (第9章 「战斗 守山人休息处」, player report 2026-10-23); its title is
  none of the cards' own maps.

Leo's 2K frames (2026-10-30, 2560x1440 scaled to 1920x1080), 第16章 安全
迪尔索特港口城市; the player's report (v0.2.21, 2026-10-29) stopped here with
「区域地图上找不到传送阵图标」:

- `port_city_inn_covers_circle_leo_2k_as_1080.jpg`: area map whose teleport
  circle is drawn under the 迪尔索特旅馆 icon (~(481, 469)); only an edge of
  its ring shows.
- `port_city_inn_menu_leo_2k_as_1080.jpg`: the same map after pressing the
  inn's place: a menu 「魔法阵 / 旅馆」 opened beside it.

YES-BD2 #69 (v0.2.29, 1080p window, 2026-11-03): a player's FPS overlay
(RivaTuner/Afterburner) over the teleport map's top-left 移动魔法阵 title.

- `teleport_map_fps_overlay_player_summary.jpg`: the player's frame, cut from
  the 问题摘要 and scaled back to 1920x1080 (the header icon is too soft to
  match on it; only the title read is tested).
- `teleport_map_fps_overlay_on_direct.jpg`: the overlay's coloured text taken
  from that frame and laid over `direct.png` (page `teleport_map`).
- `hunting_ground_fps_overlay_composite.jpg`: the same overlay over
  `hunting_ground_map_player_fhd.jpg` (page `field_map`); it hides the 战斗 tag.

2K clone frames (繁中 達雷普鎮, 2026-12-08, 2560x1440 game scaled to
1920x1080; diag/circle-menu-1208 x1x2): the area map with the character's
own marker over the circle icon (centre ~(513, 613)), standing one step
beside the circle.

- `circle_marker_south_tw_2k_as_1080.jpg`: one step south (no hand on the
  field); the marker covers the icon's lower half.
- `circle_marker_north_tw_2k_as_1080.jpg`: one step north; lower edge free.
- `circle_marker_east_tw_2k_as_1080.jpg`: one step east; left half free.
- `circle_marker_on_centre_tw_2k_as_1080.jpg`: on the circle; the icon is
  covered whole.
- `circle_marker_corner_south_tw_2k_as_1080.jpg`: a little further south
  (live e5ae77b); the marker covers only the icon's bottom, the whole glyph
  still passes (0.78).
- `circle_marker_corner_southeast_tw_2k_as_1080.jpg`: diagonal south-east;
  the marker covers the icon's lower right (glyph 0.73).
- `circle_marker_touching_south_tw_2k_as_1080.jpg`: one step south (live
  6def897); the marker only touches the icon's bottom-left (halves 0.06
  apart), yet a press on the centre opened nothing.
