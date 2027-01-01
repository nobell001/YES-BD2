<p align="center">
  <img src="icons/icon.png" alt="YES-BD2" width="140">
</p>

<h1 align="center">YES-BD2</h1>

<p align="center"><b>Open the tool, press one button, and your Brown Dust 2 dailies are done.</b><br>Works with the game in <b>Traditional</b> and <b>Simplified Chinese</b>; <b>English</b> is in testing.</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <b>English</b> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/nobell001/YES-BD2/releases/latest"><img src="https://img.shields.io/github/v/release/nobell001/YES-BD2?label=download&color=8b7fd6" alt="Download"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-8b7fd6" alt="Windows">
  <img src="https://img.shields.io/badge/1080p%20%7C%202K%20%7C%204K-8b7fd6" alt="1080p 2K 4K">
  <img src="https://img.shields.io/badge/Game%20language-Chinese%20%28TC%2C%20SC%29%20%7C%20English%20in%20testing-8b7fd6" alt="Game language: Traditional and Simplified Chinese, English in testing">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/GPL--3.0-8b7fd6" alt="GPL-3.0"></a>
</p>

> [!IMPORTANT]
> **Players: download `yes-bd2-win32-online-setup.exe` from [Releases](https://github.com/nobell001/YES-BD2/releases/latest) and install it.** The `Source code` archives and the green **Code → Download ZIP** are the source code, not the installer.
>
> **For the PC (desktop app) version of Brown Dust 2 only**; phones and emulators are not supported.
>
> **Set the game to Traditional Chinese, Simplified Chinese, or English (in testing).** The tool reads the text on the game screen; the game in Japanese or Korean is not supported yet. See [Languages](#languages).

## Disclaimer

- **Free and open source**: a personal learning project in Python, image recognition, OCR and UI automation. It costs nothing.
- **Screen and mouse only**: it never reads or changes game memory or game files.
- **Your own risk**: automation tools may break the game's or platform's terms of service. Restrictions, bans or reward rollbacks are on the user.
- **Unofficial**: not related to the developers, publishers or platforms of Brown Dust 2.
- **No paid services**: the author does not offer boosting, sell scripts or run the tool for you for a fee.

<p align="center"><img src="docs/images/en/home.jpg" alt="Today" width="820"></p>

## Features

- **Run All Dailies**: Daily Settlement (its one-press claim: Quick Hunt, Collect All, Regulars' Magic Crystals, free Draw, Content Rewards), Guild Check-in, Mirror Wars, Event battles, Tower of Redemption, junk gear, daily Refine, Affinity Counseling, GluTalk, quest rewards, Pass, free diamonds, Mail and Event rewards, in order with one press. The weeklies (Last Night, Craft Gear, weekly Steal) are in it too and are skipped once done that week.
- **Weekly Farming**: uses Absorb, Assemble and Overpower on the Story Packs for you, spread over the days of the week.
- **Weekly Steal**: walks to the NPCs you can steal from in story chapters 1–8, and each character with the Steal talent steals from each of them once a week; it can also steal on the way during Weekly Farming.
- **Daily Trade Run**: buys, cooks and sells by the sale calendar; you choose how much to keep.
- **Story Progress**: pick a Story Pack and turn it on; it finds the way, talks, interacts and skips scenes through Normal, Hard and Very Hard. It calls you for battles and steps that need a hand, can switch back to your preset team before a battle, and keeps going even when other windows cover the game.
- **Bargain Loop**: bargains with the merchant and closes the shop as many times as you set, without buying anything.
- **Talos manual**: the current stages, fought with built-in plans; cleared ones are skipped.
- **Infinite Draw**: during the Special Infinite Draw event, redraws until the costumes or the number of SSRs you want come up; buying is left to you.
- **Auto Fishing**: casts and reels by itself at the spot you choose, until you stop it, for a set number of hours, or until the bag is full. It sells fish when the bag fills up and can buy bait and better rods (silver only). With **Fill the fish index** on, it checks which fish you are missing and goes to the right spots for them.
- **Powder Crafting**: pick N gear, an enhancement level and an amount; it crafts, enhances and dismantles them into refining powder. It remembers how many are done, so you can stop and carry on later.
- **Scheduled Start**: pick a time and the dailies run by themselves, even if the tool was closed.
- **Clone Desktop**: the game runs on a separate desktop in its own window, so your mouse and keyboard stay yours.
- **Run status in the game**: a bar over the game shows what is running, with Pause and Stop; clicks go through it.
- **Today's Report**: what ran today, what failed and why, at a glance.
- **Multiple accounts**: up to 5 accounts, one after another.
- **Report a problem**: when a run gets stuck, press **Report on GitHub in one click**. The tool saves the logs and the game screen at that moment as one ZIP and opens the report page in your browser; just drag the file in.

## Highlights

- **Everything on one page**: on **Today** you pick tasks on the left and change their settings on the right; while it runs you only see the progress. Comes in lavender and dark.
- **No guessing**: it only clicks once the screen is clearly recognised. When stuck it goes back Home or stops.
- **No spending**: paid stamina, diamonds and paid items are never touched. It stops when the free attempts run out.
- **No babysitting**: a Windows notification tells you when it's done, and it can also message you on WeChat (ServerChan).
- **Updates itself**: every time it opens it checks for a new version, so there is nothing to download again.
- **1080p, 2K and 4K**: any 16:9 resolution.
- **Traditional or Simplified Chinese game, English in testing**: the tool itself comes in 5 languages.
- **Original and Standalone Client**: if both are installed, the tool asks which one to run.

## Languages

| Language | Game | Tool interface |
|---|---|---|
| English | 🧪 In testing | ✅ |
| Traditional Chinese | ✅ | ✅ |
| Simplified Chinese | ✅ | ✅ |
| Japanese | — | ✅ |
| Korean | — | ✅ |

The game in English works since v0.6.4, including the dailies, Farming and the Trade Run. A few screens are still being tested, so if a run stops, please use **Report a problem**. Change the tool's own language under **Settings → Language**; it switches right away, no restart needed.

## Start in three steps

1. Download **`yes-bd2-win32-online-setup.exe`** (about 5 MB) from [Releases](https://github.com/nobell001/YES-BD2/releases/latest) and install it. It downloads the rest while installing, so stay online. If Windows shows "Windows protected your PC", click **More info → Run anyway** (the installer isn't code-signed, so new releases get this warning).
2. Set the game language to **Traditional Chinese** or **Simplified Chinese** (or **English**, in testing) and the graphics preset to FHD.
3. Open the tool and press **Start** on the **Today** page. If the game isn't open, the tool asks whether to start it for you.

> Want to use your PC while it runs? Choose **Clone Desktop** above the Start button, then press **Start** (needs Windows Pro; a one-time setup the first time).

## More screens

<table>
  <tr>
    <td><img src="docs/images/en/trade.jpg" alt="Trade Run"></td>
    <td><img src="docs/images/en/map.jpg" alt="Farming"></td>
    <td><img src="docs/images/en/gacha.jpg" alt="Infinite Draw"></td>
  </tr>
  <tr>
    <td align="center">Trade Run: buy, cook, sell</td>
    <td align="center">Farming: the week's progress at a glance</td>
    <td align="center">Infinite Draw: stops when you get what you want</td>
  </tr>
  <tr>
    <td><img src="docs/images/en/story.jpg" alt="Story"></td>
    <td><img src="docs/images/en/fishing.jpg" alt="Auto Fishing"></td>
    <td><img src="docs/images/en/powder.jpg" alt="Powder Crafting"></td>
  </tr>
  <tr>
    <td align="center">Story: pick a pack, it plays through</td>
    <td align="center">Auto Fishing: pick a spot and start</td>
    <td align="center">Powder Crafting: choose gear and amount</td>
  </tr>
</table>

## Before you run it

- Don't lock the screen, turn it off or let the PC sleep, and don't minimise the game window.
- Turn off GPU filters, sharpening, FPS counters, recording overlays and anything else drawn over the game.
- The normal mode uses your mouse, so leave the PC alone while it runs. To keep working, use Clone Desktop.
- The tool asks for administrator rights each time it opens (Windows asks once); click "Yes".

## Something wrong?

| Problem | What to do |
|---|---|
| Can't find the game | Open the game first. If it is installed somewhere unusual, see the path settings under "Run from source" below |
| Can't recognise the screen | Check the game language is Traditional or Simplified Chinese (or English, in testing), the resolution is 16:9, and nothing covers the game |
| One item keeps failing | Open **Reports** for the reason, then press **Report on GitHub in one click** under **Report a problem** |

The report file contains the game screen at that moment and may show your in-game account details, so check it before uploading. No GitHub account? You can send the file to the author instead.

<details>
<summary><b>Setting up the clone desktop</b></summary>

The clone desktop runs the game in a separate desktop window, so you can keep using your PC and your mouse and keyboard are never taken.

**You need**

- Windows 10/11 Pro, Enterprise or Education. Home doesn't work.
- Windows' "Remote Desktop Services" present and not disabled. The clone is this PC connecting to itself over Remote Desktop, and system optimizer/cleanup tools or trimmed Windows builds often touch it. The tool checks first; if it is disabled, press "Turn it on for me" (other PCs still can't connect).
- Your Windows account password (for a Microsoft account, your Microsoft password). A PIN won't work.

**First time**

1. On Today choose "Clone Desktop" and press "Start" → "First-time setup", and click "Yes" when Windows asks.
2. On a PC with a Microsoft account limited to Windows Hello sign-in, the tool asks you to press "Turn it off for me".
3. Press "Start" again → "Go", and click "Yes" when Windows asks.
4. In the sign-in box type your Windows account password (not the PIN) and tick "Remember my credentials" so you don't have to type it again.
5. When the clone window opens, the game and dailies start by themselves; follow progress in the tool. It keeps running when minimized; closing it with X ends the clone and closes the game and tool inside.

To undo: Settings → "Undo Clone Desktop setup" → "Undo".

**Common problems**

| Problem | What to do |
|---|---|
| Sign-in fails, password rejected | Type the account password, not the PIN; for a Microsoft account use the Microsoft password; if only Windows Hello is allowed, press "Turn it off for me" first |
| "516" or "Remote access to the server is not enabled / the remote computer is turned off" | The clone couldn't be reached; it's not a password problem. Try in order: reopen the tool and press again → restart the PC and try again (often needed right after setup) → PCs that used optimizer/cleanup tools or RDP Wrapper may not support it. If it still fails, open an [issue](https://github.com/nobell001/YES-BD2/issues) with `%LOCALAPPDATA%\bd2-auto\clone-desktop\viewer.log` |
| The clone program is gone | An antivirus may have deleted it: add `%LOCALAPPDATA%\bd2-auto\clone-desktop` to its trusted list, then press "First-time setup" again |
| The PC won't shut down | Close the clone window with X first, or in Task Manager → Users, sign out the same-named user with fewer processes |

</details>

## Which file to download

| File | Notes |
|---|---|
| `yes-bd2-win32-online-setup.exe` | **Pick this one.** About 5 MB; fetches the rest while installing, usually faster |
| `yes-bd2-win32-Full-setup.exe` | Full offline installer, a large file; only if you can't be online while installing |

The `Source code` archives GitHub adds and `yes-bd2-win32.zip` are not installers; players don't need them.

<details>
<summary><b>Run from source (developers)</b></summary>

Running from source **does not update automatically**; use `git pull`.

```powershell
git clone https://github.com/nobell001/YES-BD2.git
cd YES-BD2
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start.bat
```

If the game is not in the default location, set these before starting:

```powershell
$env:OK_BD2_LAUNCHER_PATH = "C:\Path\To\Browndust2Starter.exe"
$env:OK_BD2_GAME_PATH = "D:\Path\To\BrownDust II.exe"
```

Dependencies come from `pyproject.toml` and `uv.lock`; `requirements*.txt` are exported by uv, so don't edit them by hand.

```powershell
.\scripts\run_checks.ps1 -Mode Focused -Tests tests.test_pvp_task   # only the affected tests
.\scripts\run_checks.ps1 -Mode Final                                # full check before committing
```

More: [Architecture](docs/architecture.md) · [Release checklist](docs/release-checklist.md) · [PyAppify release flow](docs/pyappify-release-flow.md) (in Chinese)

</details>

## Thanks

YES-BD2 is built on [GodRaymond233/ok-bd2](https://github.com/GodRaymond233/ok-bd2); the framework and one-click updates come from [ok-script](https://github.com/ok-oldking/ok-script). Thanks also to:

- [BD2DB](https://browndust2-db.souseha.com/): game names and data
- [時樂淵](https://space.bilibili.com/14949646) on bilibili: the trade-run selling sheet
- [BetterGI](https://github.com/babalae/better-genshin-impact), [ChildStream](https://github.com/mattxslv/childstream): the Clone Desktop approach and viewer window
- [JZPPP/MaaBD2](https://github.com/JZPPP/MaaBD2): map collection routes

The tool's About page lists every credit; third-party dependencies and assets are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

- The code is released under [GPL-3.0](LICENSE), the same as ok-bd2. If you share it or publish a modified version, you must keep the author and license notices and provide the complete source code; modified versions must say they were modified. Please also link to this project.
- The YES-BD2 name, icon and mascot identify this project and are not covered by GPL-3.0. Without permission, do not use them to pose as the official project, to speak for the author, or to suggest that a paid version is connected to this project.
- The author offers no paid version and has not appointed anyone to sell it, act as an agent or provide paid activation.
- Game names, screenshots, icons and UI assets belong to their respective owners.

## ☕ Buy me a coffee

Leave the dailies to YES-BD2 and spend the time on the fun parts.

If it works well for you, come cheer me on at Afdian! 💜

<a href="https://afdian.com/a/Hooooooocha"><img src="docs/images/en/sponsor.svg" alt="Support me on Afdian" height="48"></a>
