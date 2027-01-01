<p align="center">
  <img src="icons/icon.png" alt="YES-BD2" width="140">
</p>

<h1 align="center">YES-BD2</h1>

<p align="center"><b>打开工具，按一下，棕色尘埃2 的日常就跑完了。</b><br>现在支持<b>简体中文</b>、<b>繁体中文</b>游戏，<b>英文</b>游戏测试中。</p>

<p align="center">
  <b>简体中文</b> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/nobell001/YES-BD2/releases/latest"><img src="https://img.shields.io/github/v/release/nobell001/YES-BD2?label=%E4%B8%8B%E8%BD%BD&color=8b7fd6" alt="下载"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-8b7fd6" alt="Windows">
  <img src="https://img.shields.io/badge/1080p%20%7C%202K%20%7C%204K-8b7fd6" alt="1080p 2K 4K">
  <img src="https://img.shields.io/badge/%E6%B8%B8%E6%88%8F%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%B8%AD%20%7C%20%E7%B9%81%E4%B8%AD%20%7C%20English%20%E6%B5%8B%E8%AF%95%E4%B8%AD-8b7fd6" alt="游戏语言 简中 繁中 英文测试中">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/GPL--3.0-8b7fd6" alt="GPL-3.0"></a>
</p>

> [!IMPORTANT]
> **玩家请到 [Releases](https://github.com/nobell001/YES-BD2/releases/latest) 下载 `yes-bd2-win32-online-setup.exe` 安装。** 页面上的 `Source code` 和绿色「Code → Download ZIP」是源码，不是安装包。
>
> **只支持电脑版（桌面应用程序）的棕色尘埃2**，不支持手机和模拟器。
>
> **游戏语言请用简体中文或繁体中文，英文版测试中。** 工具是看游戏画面上的字来操作的，日文、韩文游戏还不支持。详见[支持的语言](#支持的语言)。

## 免责声明

- **免费、开源**：个人学习 Python、图像识别、OCR 与界面自动化的作品，不收任何费用。
- **只看画面、模拟鼠标**：不读取、不修改游戏内存和游戏文件。
- **风险自负**：自动化工具可能违反游戏或平台的服务条款，帐号被限制、封禁或奖励被回收，由使用者自行承担。
- **非官方**：和棕色尘埃2 的开发商、发行商及平台没有任何关系。
- **不提供收费服务**：作者不做代练、卖脚本、付费代挂。

<p align="center"><img src="docs/images/zh-CN/home.jpg" alt="今天" width="820"></p>

## 功能

- **一键日常**：每日结算（一键进行：快速狩猎、收菜、常客圣石、免费抽抽乐、游戏内容奖励）、公会签到、镜中之战、活动战斗、救赎之塔、烂装分解、每日精炼、亲密度谈心、格鲁Talk、任务奖励、通行证、免费钻石、邮件、活动奖励，按一下按顺序跑完。周常（末日之书、制作装备、每周偷窃）也在里面，这周做过就跳过。
- **每周跑图**：剧情卡带的吸收、召集、压制自动放，一周的量分到每天跑。
- **每周偷窃**：剧情第 1–8 章能偷的 NPC，自己走过去，每个有偷窃天赋的角色每周各偷一次；也可以设置跑图时顺路偷。
- **每日跑商**：买进、做料理、照出售日历卖出，要留多少自己定。
- **推剧情**：选好卡带开启，自己寻路、互动、跳过剧情，普通、困难、超困难一路推完。战斗和要手动的步骤会停下来叫你，也可以设置战斗前自动换回你的预设队伍，游戏被别的窗口盖住也照跑。
- **循环砍价**：到商人处砍价、关商店，重复你设置的次数，不买东西。
- **塔洛斯教材**：本期的关卡照内建的打法自动打，打过的跳过。
- **无限抽抽乐**：活动期间的特别无限抽抽乐，抽到你要的服装或 SSR 张数就停，购买由你自己按。
- **自动钓鱼**：自己抛竿、拉竿，可选钓场；一直钓、钓几小时或背包满就停。背包满了自动卖鱼，鱼饵和更好的钓竿也可以自动买（只用银币）。打开「自动补图鉴」，会看图鉴缺什么鱼，自己去对的钓场钓。
- **自动搓粉**：选好 N 装备、强化等级和件数，自动制作、强化、分解成精炼粉末。会记住做了几件，中途停下可以接着做。
- **定时启动**：设置几点，时间到了自动跑日常，工具没开也会自己打开。
- **桌面分身**：游戏在另一个独立的桌面窗口里跑，你照常用电脑，鼠标键盘不会被抢。
- **游戏里显示进度**：跑的时候游戏上方显示正在跑什么，有暂停、停止按钮，不挡点击。
- **今日报表**：今天跑了什么、哪一项失败、为什么失败，一眼看完。
- **多帐号**：最多 5 个帐号，一个跑完换下一个。
- **回报问题**：卡住时按「一键回报到 GitHub」，工具把日志和当时的画面存成一个 ZIP，浏览器自动打开回报页，把文件拖进去就好。

## 特点

- **一页就看完**：「今天」左边选任务，右边直接改设置，跑的时候只显示进度。有淡紫和深色两种外观。
- **认不准就不按**：画面没认清楚就不点，卡住会回主页或停下来，不会乱点。
- **不花钱**：付费体力、钻石、付费道具一律不碰，免费次数用完就停。
- **不用盯着**：跑完会在 Windows 右下角通知你，也可以发到微信（Server酱）。
- **会自己更新**：每次打开工具都会检查新版本，不用重新下载。
- **1080p、2K、4K 都能用**：只要是 16:9。
- **简中、繁中游戏都能用，英文测试中**：工具界面另有 5 种语言可选。
- **原版、独立客户端都能用**：两个都装了的话，工具会让你选要跑哪一个。

## 支持的语言

| 语言 | 游戏 | 工具界面 |
|---|---|---|
| 简体中文 | ✅ | ✅ |
| 繁体中文 | ✅ | ✅ |
| English | 🧪 测试中 | ✅ |
| 日本語 | — | ✅ |
| 한국어 | — | ✅ |

英文版游戏从 v0.6.4 开始可以跑，一键日常、跑图、跑商都在内；少数画面还在实测，停住的话请用「回报问题」告诉我们。工具界面的语言在「设置 → 语言」切换，选好马上换，不用重开。

## 三步开始

1. 到 [Releases](https://github.com/nobell001/YES-BD2/releases/latest) 下载 **`yes-bd2-win32-online-setup.exe`**（约 5 MB），安装。安装时会联网下载其余部分，请保持网络连接。如果 Windows 跳出「已保护你的电脑」，点「更多信息 → 仍要运行」（安装包没有付费签名，新发布的文件都会这样）。
2. 游戏语言用**简体中文**或**繁体中文**（英文测试中），画质选 FHD。
3. 打开工具，在「今天」按「**开始**」。游戏没开的话，工具会先问你要不要帮你开。

> 想边跑边用电脑？在「开始」上面选「**桌面分身**」再按「开始」（需要 Windows 专业版，第一次要设置一下）。

## 更多画面

<table>
  <tr>
    <td><img src="docs/images/zh-CN/trade.jpg" alt="跑商"></td>
    <td><img src="docs/images/zh-CN/map.jpg" alt="跑图"></td>
    <td><img src="docs/images/zh-CN/gacha.jpg" alt="无限抽抽乐"></td>
  </tr>
  <tr>
    <td align="center">跑商：买、做、卖</td>
    <td align="center">跑图：一周进度一目了然</td>
    <td align="center">无限抽抽乐：抽到想要的就停</td>
  </tr>
  <tr>
    <td><img src="docs/images/zh-CN/story.jpg" alt="推剧情"></td>
    <td><img src="docs/images/zh-CN/fishing.jpg" alt="自动钓鱼"></td>
    <td><img src="docs/images/zh-CN/powder.jpg" alt="自动搓粉"></td>
  </tr>
  <tr>
    <td align="center">推剧情：选好卡带一路推完</td>
    <td align="center">自动钓鱼：选好钓场就开始</td>
    <td align="center">自动搓粉：选装备和件数</td>
  </tr>
</table>

## 跑之前注意

- 不要锁屏、关屏幕或让电脑睡眠，游戏窗口不要最小化。
- 关掉显卡滤镜、锐化、FPS 显示、录屏悬浮窗这类盖在画面上的东西。
- 一般模式会用你的鼠标，跑的时候别动电脑；要同时用电脑就用桌面分身。
- 工具每次打开会要管理员权限（Windows 会问一次），点「是」就好。

## 遇到问题

| 状况 | 怎么办 |
|---|---|
| 找不到游戏 | 先把游戏打开；装在特别的位置的话，见下面「从源码运行」的路径设置 |
| 认不出画面 | 检查游戏语言是不是简体、繁体中文（英文测试中）、是不是 16:9、有没有东西挡住游戏 |
| 某一项一直失败 | 打开「报表」看失败原因，再到「回报问题」按「一键回报到 GitHub」 |

回报文件里有当时的游戏画面，可能看得到游戏帐号资讯，上传之前先看一下。没有 GitHub 帐号的话，把文件发给作者也可以。

<details>
<summary><b>桌面分身怎么设置</b></summary>

桌面分身让游戏在另一个独立的桌面窗口里跑，你照常用电脑，鼠标键盘不会被抢。

**需要**

- Windows 10/11 专业版、企业版或教育版。家庭版不能用。
- Windows 的「远程桌面服务」还在、没被停用。分身是这台电脑用远程桌面连自己，用过系统优化／精简工具或精简版 Windows 的电脑常会动到它；工具会先检查，被停用时可以按「帮我打开」（不会让别的电脑连进来）。
- 知道 Windows 帐户的密码（Microsoft 帐户就是微软帐户密码）。PIN 不行。

**第一次**

1. 在「今天」选「桌面分身」，按「开始」→「第一次设置」，Windows 确认按「是」。
2. 用 Microsoft 帐户、而且只允许 Windows Hello 登录的电脑，工具会请你按「帮我关掉」。
3. 再按一次「开始」→「前往」，Windows 确认按「是」。
4. 登录框打 Windows 帐户密码（不是 PIN），勾「记住我的凭据」，之后就不用再打。
5. 分身窗口打开后，游戏和日常会自己开始，进度在工具里看。分身窗口缩小也照跑；按 X 会结束分身，里面的游戏和工具一起关。

不想用了：「设置」→「还原桌面分身」→「还原」。

**常见问题**

| 状况 | 怎么办 |
|---|---|
| 登录失败、密码不对 | 打帐户密码不是 PIN；Microsoft 帐户要打微软帐户密码；只允许 Windows Hello 的话先按「帮我关掉」 |
| 出现「516」或「未启用对服务器的远程访问／远程计算机已关闭」 | 这是连不上分身，不是密码问题。依序试：重开工具再按一次 → 重新开机再试（刚设置完常要重开机）→ 用过系统优化／精简工具或装过 RDP Wrapper 的电脑可能不能用。还不行请到 [Issues](https://github.com/nobell001/YES-BD2/issues) 附上 `%LOCALAPPDATA%\bd2-auto\clone-desktop\viewer.log` |
| 分身程序不见了 | 防毒软件（例如 360、火绒）可能删掉了：把 `%LOCALAPPDATA%\bd2-auto\clone-desktop` 设为信任，再按「第一次设置」 |
| 电脑关不了机 | 先按 X 关掉分身窗口；或在任务管理器 →「用户」里注销进程较少的同名用户 |

</details>

## 下载哪个文件

| 文件 | 说明 |
|---|---|
| `yes-bd2-win32-online-setup.exe` | **选这个**。约 5 MB，安装时再联网下载其余部分，通常比较快 |
| `yes-bd2-win32-Full-setup.exe` | 完整离线安装包，文件很大；安装时不能联网才用 |

GitHub 自动附的 `Source code` 压缩包和 `yes-bd2-win32.zip` 不是安装包，一般玩家不用下载。

<details>
<summary><b>从源码运行（开发者）</b></summary>

源码方式**不会自动更新**，需要自己 `git pull`。

```powershell
git clone https://github.com/nobell001/YES-BD2.git
cd YES-BD2
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start.bat
```

游戏不在默认位置时，启动前先设置：

```powershell
$env:OK_BD2_LAUNCHER_PATH = "C:\Path\To\Browndust2Starter.exe"
$env:OK_BD2_GAME_PATH = "D:\Path\To\BrownDust II.exe"
```

依赖以 `pyproject.toml` 和 `uv.lock` 为准，`requirements*.txt` 由 uv 导出，不要手改。

```powershell
.\scripts\run_checks.ps1 -Mode Focused -Tests tests.test_pvp_task   # 只跑受影响的测试
.\scripts\run_checks.ps1 -Mode Final                                # 提交前完整检查
```

更多：[架构说明](docs/architecture.md) · [发布检查清单](docs/release-checklist.md) · [PyAppify 发布流程](docs/pyappify-release-flow.md)

</details>

## 致谢

YES-BD2 基于 [GodRaymond233/ok-bd2](https://github.com/GodRaymond233/ok-bd2) 制作，框架和一键更新来自 [ok-script](https://github.com/ok-oldking/ok-script)。也谢谢：

- [BD2DB 图鉴](https://browndust2-db.souseha.com/)：游戏名称与资料
- B站 [時樂淵](https://space.bilibili.com/14949646)：跑商售卖物品表
- [BetterGI](https://github.com/babalae/better-genshin-impact)、[ChildStream](https://github.com/mattxslv/childstream)：桌面分身的做法与画面窗口
- [JZPPP/MaaBD2](https://github.com/JZPPP/MaaBD2)：地图采集路线参考

工具「关于」页有完整致谢；第三方依赖与素材见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 授权

- 程序代码以 [GPL-3.0](LICENSE) 发布（与 ok-bd2 相同）。转发或发布修改版时，必须保留作者和授权说明，并提供完整源代码；改过的版本要写明已修改。也请附上本项目链接。
- 「YES-BD2」名称、图标和吉祥物用来识别本项目，不在 GPL-3.0 授权范围内。未经同意，不得用来冒充官方、代表作者，或让人误以为收费版本与本项目有关。
- 作者没有推出收费版，也没有委托任何人销售、代理或提供付费激活。
- 游戏名称、截图、图标与界面素材的权利属于各自的权利方。

## ☕ 请作者喝杯咖啡

日常交给 YES-BD2，省下来的时间拿去玩更开心的。

用得顺手的话，来爱发电给我充点电吧！💜

<a href="https://afdian.com/a/Hooooooocha"><img src="docs/images/zh-CN/sponsor.svg" alt="在爱发电支持我" height="48"></a>
