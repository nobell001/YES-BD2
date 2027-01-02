# UI pictures

Pictures used only by the new main window (`src/ui/shell`).

- `icons/`: Lucide icons (ISC licence, see `icons/LICENSE`), stroke SVGs
  tinted at runtime.
  `icons/github.svg`, `icons/bilibili.svg` and `icons/afdian.svg` are those
  sites' logos (Simple Icons, CC0-1.0) for 相关链接 in 设置; filled shapes,
  not lines.
- `cartridges/`: cartridge shells cut out of the recognition templates in
  `recognition-assets/template-assets/shop/cartridges` (S = story, R =
  character), background made transparent.
- `dishes/`: copies of the cooking templates in
  `recognition-assets/template-assets/image/Shop`; `index.json` maps the
  dish name to its file.
  The 地狱火紫菜包饭 template was captured greyed out, so its copy here is
  brightened (×2.2 per channel) to match the other dishes.
- `items/`: sale-item icons, see `items/SOURCE.md`.
- `bargain/sticker.png`: the 循环砍价 picture, a 贴纸 (sticker) cut out of
  Leo's 4K game screenshot (2026-10-11), dark background made transparent.
  Game art belongs to the game's publisher.
- `cartridges/SQUARE.png`: the 梦幻广场 card's label art, a copy of the
  recognition template `Q_square.png` (the 跑商 page's 买 card).
- `cartridges/SQUARE_SHELL.png`: that art on story cartridge 1's shell
  (`S1.png`), so 广场 looks like a cartridge beside 第一章 on the 跑商 page
  (Leo 2026-11-18 「第一章是像卡帶圖標 活動廣場的卻不是」).
- `preset_icons/preset_icon_01..21.png`: the 21 pictures a saved team preset
  can carry in front of its name (the game's 「設定預設資訊」), white glyph as
  grey coverage, cut from Leo's 2K 桌面分身 (繁中, 2026-12-17).  The 推剧情
  page tints them to the game's six colours, and
  `src/tasks/main_story/preset_icons.py` matches their outlines against a
  preset row.  Game art belongs to the game's publisher.
- `gather/`: the 自动采集 page's things and tools (石头 ... 坚硬木材, 石镐, 石斧),
  the game's own item art as BD2DB hosts it, resized (2026-12-30).
  `hero/gather.jpg` is cut from Leo's 2K screenshot of his 领地.
  Game art belongs to the game's publisher.
- `guide/update_event_story_{cn,tw}.jpg`: the event page's 剧情 / 故事 button,
  circled, for the 更新内容 window (`PICTURES` in `src/ui/shell/update_notes.py`);
  cut from Leo's 4K screenshot and the 2K 桌面分身 (2027-01-01).
  Game art belongs to the game's publisher.
