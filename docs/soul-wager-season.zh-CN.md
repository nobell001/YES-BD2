# 魂之盘换季怎么更新

魂之盘（死魂之盘）每一季会换盘和敌人，也可能加新棋子。
程式里没有写死第几季，换季只改 `src/tasks/soul_wager/data/` 里的三个文件。

| 文件 | 内容 | 怎么来 |
|---|---|---|
| `items.json` | 所有棋子：形状、价格、数值、技能 | `python tools/fetch_souseha_soul_wager.py`（从 BD2DB 抓，要装 node） |
| `season.json` | 这一季有哪些盘、每关的敌人站哪一格、敌人的卡片、开局有什么 | 进游戏看，见下面 |
| `worths.json` | 每一盘买什么单位划算 | `python tools/soul_wager_worths.py`（在电脑上模拟，不用开游戏） |

## 还没更新时工具会怎样

- 盘的名字或关数不在 `season.json` 里：照关数最像、在列表里位置最近的那一盘来打，日志写「可能换季了」，不写估计胜率。
- 开局的单位、魂币和资料不一样：不买东西，停下来说明原因。
- 商店里有没见过的棋子：认不出名字就跳过，不会买。

## 步骤

1. 跑 `python tools/fetch_souseha_soul_wager.py`。
   最后会列出它看不懂的技能句子，有的话在 `tools/soul_wager_effects.py` 补上，再跑一次。
2. 进魂之盘大厅，一盘一盘看，改 `season.json`：
   - `season`、`until`：第几季、哪天结束。
   - `start`：新开一局时有几个魂币，地块和单位放在哪（`[棋子编号, 列, 行]`，左上角是 0, 0）。
   - `boards`：照大厅的顺序写盘的简中名字，`tw` 是繁中游戏里的名字（不一定只是繁简不同：「废弃据点」是「沒落的據點」），
     `stages` 是关数，`grids` 是每一关「确认阵形」画面的 7×7 格。
     每种敌人用一个字代表，空格写 `·`。占几格的敌人，每一格都写同一个字。
   - `units`：每种敌人一条，`letter` 是上面用的字，`stats` 依次是
     冷却秒数、最低伤害、最高伤害、命中率、每次耗的耐力、1 近程或 2 远程（不攻击的写 `[秒数, 0, 0, 100, 0, 0]`），
     `size` 是宽和高（一格的不用写），`marks` 是 ✦ 在哪几格（从它左上角算），
     `skill` 的写法和 `items.json` 一样，意思看 `fight.py` 的 `_learn`、`_do`。
   - 同一个名字在不同盘可能数值不同（第 4 季的使徒伯克有三种），分成几条、用不同的字。
3. 跑 `python tools/soul_wager_worths.py`，一盘大约要十几分钟到半小时。
   再跑 `python tools/soul_wager_worths.py --check 32` 看每盘模拟的通关率。
4. 跑测试：`tests.test_soul_wager_plan`（会检查每一关都有敌人、用到的字都有定义）和另外四个 `test_soul_wager_*`。
5. 实际打一局，比较日志里的「估计胜率」和真的输赢。差很多就是有敌人的卡片或技能抄错。

规则本身变了（魂币、挑战次数、棋盘大小、生命力算法）才需要改程式：
`fight.py`、`teams.py`、`board.py` 开头的常数，和 `SoulWagerTask.py` 的 `WON_COINS`、`LOST_COINS`。

第 4 季的卡片图片和读「确认阵形」的脚本在 `scratch/soul-wager-1225` 分支的 `scratch-1225/soul-wager-3/`。
