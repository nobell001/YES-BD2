<p align="center">
  <img src="icons/icon.png" alt="YES-BD2" width="140">
</p>

<h1 align="center">YES-BD2</h1>

<p align="center"><b>打開工具，按一下，棕色塵埃2 的日常就跑完了。</b><br>現在支援<b>繁體中文</b>、<b>簡體中文</b>遊戲，<b>英文</b>遊戲測試中。</p>

<p align="center">
  <a href="README.md">简体中文</a> · <b>繁體中文</b> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/nobell001/YES-BD2/releases/latest"><img src="https://img.shields.io/github/v/release/nobell001/YES-BD2?label=%E4%B8%8B%E8%BC%89&color=8b7fd6" alt="下載"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-8b7fd6" alt="Windows">
  <img src="https://img.shields.io/badge/1080p%20%7C%202K%20%7C%204K-8b7fd6" alt="1080p 2K 4K">
  <img src="https://img.shields.io/badge/%E9%81%8A%E6%88%B2%E8%AA%9E%E8%A8%80-%E7%B9%81%E4%B8%AD%20%7C%20%E7%B0%A1%E4%B8%AD%20%7C%20English%20%E6%B8%AC%E8%A9%A6%E4%B8%AD-8b7fd6" alt="遊戲語言 繁中 簡中 英文測試中">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/GPL--3.0-8b7fd6" alt="GPL-3.0"></a>
</p>

> [!IMPORTANT]
> **玩家請到 [Releases](https://github.com/nobell001/YES-BD2/releases/latest) 下載 `yes-bd2-win32-online-setup.exe` 安裝。** 頁面上的 `Source code` 和綠色「Code → Download ZIP」是原始碼，不是安裝檔。
>
> **只支援電腦版（桌面應用程式）的棕色塵埃2**，不支援手機和模擬器。
>
> **遊戲語言請用繁體中文或簡體中文，英文版測試中。** 工具是看遊戲畫面上的字來操作的，日文、韓文遊戲還不支援。詳見[支援的語言](#支援的語言)。

## 免責宣告

- **免費、開源**：個人學習 Python、影像識別、OCR 與介面自動化的作品，不收任何費用。
- **只看畫面、模擬滑鼠**：不讀取、不修改遊戲記憶體和遊戲檔案。
- **風險自負**：自動化工具可能違反遊戲或平台的服務條款，帳號被限制、封禁或獎勵被回收，由使用者自行承擔。
- **非官方**：和棕色塵埃2 的開發商、發行商及平台沒有任何關係。
- **不提供收費服務**：作者不做代練、賣腳本、付費代掛。

<p align="center"><img src="docs/images/zh-TW/home.jpg" alt="今天" width="820"></p>

## 功能

- **一鍵日常**：每日結算（一鍵進行：快速狩獵、收菜、常客聖石、免費抽抽樂、遊戲內容獎勵）、公會簽到、鏡中之戰、活動戰鬥、救贖之塔、爛裝分解、每日精煉、親密度談心、格魯Talk、任務獎勵、通行證、免費鑽石、郵件、活動獎勵，按一下按順序跑完。週常（末日之書、製作裝備、每週偷竊）也在裡面，這週做過就跳過。
- **每週跑圖**：故事遊戲卡帶的吸收、召集、壓制自動放，一週的量分到每天跑。
- **每週偷竊**：故事第 1–8 章能偷的 NPC，自己走過去，每個有偷竊天賦的角色每週各偷一次；也可以設定跑圖時順路偷。
- **每日跑商**：買進、做料理、照出售日曆賣出，要留多少自己定。
- **推劇情**：選好卡帶開啟，自己尋路、互動、跳過劇情，普通、困難、超困難一路推完。戰鬥和要手動的步驟會停下來叫你，也可以設定戰鬥前自動換回你的預設隊伍，遊戲被別的視窗蓋住也照跑。
- **循環討價還價**：到商人處討價還價、關商店，重複你設定的次數，不買東西。
- **塔洛斯教材**：本期的關卡照內建的打法自動打，打過的跳過。
- **無限抽抽樂**：活動期間的特別無限抽抽樂，抽到你要的服裝或 SSR 張數就停，購買由你自己按。
- **自動釣魚**：自己拋竿、拉竿，可選釣場；一直釣、釣幾小時或背包滿就停。背包滿了自動賣魚，魚餌和更好的釣竿也可以自動買（只用銀幣）。打開「自動補圖鑑」，會看圖鑑缺什麼魚，自己去對的釣場釣。
- **自動搓粉**：選好 N 裝備、強化等級和件數，自動製作、強化、分解成精煉粉末。會記住做了幾件，中途停下可以接著做。
- **定時啟動**：設定幾點，時間到了自動跑日常，工具沒開也會自己打開。
- **桌面分身**：遊戲在另一個獨立的桌面視窗裡跑，你照常用電腦，滑鼠鍵盤不會被搶。
- **遊戲裡顯示進度**：跑的時候遊戲上方顯示正在跑什麼，有暫停、停止按鈕，不擋點擊。
- **今日報表**：今天跑了什麼、哪一項失敗、為什麼失敗，一眼看完。
- **多帳號**：最多 5 個帳號，一個跑完換下一個。
- **回報問題**：卡住時按「一鍵回報到 GitHub」，工具把日誌和當時的畫面存成一個 ZIP，瀏覽器自動打開回報頁，把檔案拖進去就好。

## 特點

- **一頁就看完**：「今天」左邊選任務，右邊直接改設定，跑的時候只顯示進度。有淡紫和深色兩種外觀。
- **認不準就不按**：畫面沒認清楚就不點，卡住會回主頁或停下來，不會亂點。
- **不花錢**：付費體力、鑽石、付費道具一律不碰，免費次數用完就停。
- **不用盯著**：跑完會在 Windows 右下角通知你，也可以發到微信（Server醬）。
- **會自己更新**：每次打開工具都會檢查新版本，不用重新下載。
- **1080p、2K、4K 都能用**：只要是 16:9。
- **繁中、簡中遊戲都能用，英文測試中**：工具介面另有 5 種語言可選。
- **原版、獨立客戶端都能用**：兩個都裝了的話，工具會讓你選要跑哪一個。

## 支援的語言

| 語言 | 遊戲 | 工具介面 |
|---|---|---|
| 繁體中文 | ✅ | ✅ |
| 簡體中文 | ✅ | ✅ |
| English | 🧪 測試中 | ✅ |
| 日本語 | — | ✅ |
| 한국어 | — | ✅ |

英文版遊戲從 v0.6.4 開始可以跑，一鍵日常、跑圖、跑商都在內；少數畫面還在實測，停住的話請用「回報問題」告訴我們。工具介面的語言在「設定 → 語言」切換，選好馬上換，不用重開。

## 三步開始

1. 到 [Releases](https://github.com/nobell001/YES-BD2/releases/latest) 下載 **`yes-bd2-win32-online-setup.exe`**（約 5 MB），安裝。安裝時會連網下載其餘部分，請保持網路連線。如果 Windows 跳出「已保護您的電腦」，按「其他資訊 → 仍要執行」（安裝檔沒有付費簽章，新發布的檔案都會這樣）。
2. 遊戲語言用**繁體中文**或**簡體中文**（英文測試中），畫質選 FHD。
3. 打開工具，在「今天」按「**開始**」。遊戲沒開的話，工具會先問你要不要幫你開。

> 想邊跑邊用電腦？在「開始」上面選「**桌面分身**」再按「開始」（需要 Windows 專業版，第一次要設定一下）。

## 更多畫面

<table>
  <tr>
    <td><img src="docs/images/zh-TW/trade.jpg" alt="跑商"></td>
    <td><img src="docs/images/zh-TW/map.jpg" alt="跑圖"></td>
    <td><img src="docs/images/zh-TW/gacha.jpg" alt="無限抽抽樂"></td>
  </tr>
  <tr>
    <td align="center">跑商：買、做、賣</td>
    <td align="center">跑圖：一週進度一目瞭然</td>
    <td align="center">無限抽抽樂：抽到想要的就停</td>
  </tr>
  <tr>
    <td><img src="docs/images/zh-TW/story.jpg" alt="推劇情"></td>
    <td><img src="docs/images/zh-TW/fishing.jpg" alt="自動釣魚"></td>
    <td><img src="docs/images/zh-TW/powder.jpg" alt="自動搓粉"></td>
  </tr>
  <tr>
    <td align="center">推劇情：選好卡帶一路推完</td>
    <td align="center">自動釣魚：選好釣場就開始</td>
    <td align="center">自動搓粉：選裝備和件數</td>
  </tr>
</table>

## 跑之前注意

- 不要鎖定螢幕、關螢幕或讓電腦睡眠，遊戲視窗不要最小化。
- 關掉顯示卡濾鏡、銳化、FPS 顯示、錄影浮動視窗這類蓋在畫面上的東西。
- 一般模式會用你的滑鼠，跑的時候別動電腦；要同時用電腦就用桌面分身。
- 工具每次開啟會要系統管理員權限（Windows 會問一次），點「是」就好。

## 遇到問題

| 狀況 | 怎麼辦 |
|---|---|
| 找不到遊戲 | 先把遊戲打開；裝在特別的位置的話，見下面「從原始碼執行」的路徑設定 |
| 認不出畫面 | 檢查遊戲語言是不是繁體、簡體中文（英文測試中）、是不是 16:9、有沒有東西擋住遊戲 |
| 某一項一直失敗 | 打開「報表」看失敗原因，再到「回報問題」按「一鍵回報到 GitHub」 |

回報檔案裡有當時的遊戲畫面，可能看得到遊戲帳號資訊，上傳之前先看一下。沒有 GitHub 帳號的話，把檔案傳給作者也可以。

<details>
<summary><b>桌面分身怎麼設定</b></summary>

桌面分身讓遊戲在另一個獨立的桌面視窗裡跑，你照常用電腦，滑鼠鍵盤不會被搶。

**需要**

- Windows 10/11 專業版、企業版或教育版。家用版不能用。
- Windows 的「遠端桌面服務」還在、沒被停用。分身是這台電腦用遠端桌面連自己，用過系統優化／精簡工具或精簡版 Windows 的電腦常會動到它；工具會先檢查，被停用時可以按「幫我打開」（不會讓別的電腦連進來）。
- 知道 Windows 帳號的密碼（Microsoft 帳號就是微軟帳號密碼）。PIN 不行。

**第一次**

1. 在「今天」選「桌面分身」，按「開始」→「第一次設定」，Windows 確認按「是」。
2. 用 Microsoft 帳號、而且只允許 Windows Hello 登入的電腦，工具會請你按「幫我關掉」。
3. 再按一次「開始」→「前往」，Windows 確認按「是」。
4. 登入框打 Windows 帳號密碼（不是 PIN），勾「記住我的認證」，之後就不用再打。
5. 分身視窗打開後，遊戲和日常會自己開始，進度在工具裡看。分身視窗縮小也照跑；按 X 會結束分身，裡面的遊戲和工具一起關。

不想用了：「設定」→「還原桌面分身」→「還原」。

**常見問題**

| 狀況 | 怎麼辦 |
|---|---|
| 登入失敗、密碼不對 | 打帳號密碼不是 PIN；Microsoft 帳號要打微軟帳號密碼；只允許 Windows Hello 的話先按「幫我關掉」 |
| 出現「516」或「未啟用對伺服器的遠端存取／遠端電腦已關閉」 | 這是連不上分身，不是密碼問題。依序試：重開工具再按一次 → 重新開機再試（剛設定完常要重開機）→ 用過系統優化／精簡工具或裝過 RDP Wrapper 的電腦可能不能用。還不行請到 [Issues](https://github.com/nobell001/YES-BD2/issues) 附上 `%LOCALAPPDATA%\bd2-auto\clone-desktop\viewer.log` |
| 分身程式不見了 | 防毒軟體（例如 360、火絨）可能刪掉了：把 `%LOCALAPPDATA%\bd2-auto\clone-desktop` 設為信任，再按「第一次設定」 |
| 電腦關不了機 | 先按 X 關掉分身視窗；或在工作管理員 →「使用者」裡登出處理程序較少的同名使用者 |

</details>

## 下載哪個檔案

| 檔案 | 說明 |
|---|---|
| `yes-bd2-win32-online-setup.exe` | **選這個**。約 5 MB，安裝時再連網下載其餘部分，通常比較快 |
| `yes-bd2-win32-Full-setup.exe` | 完整離線安裝包，檔案很大；安裝時不能連網才用 |

GitHub 自動附的 `Source code` 壓縮包和 `yes-bd2-win32.zip` 不是安裝包，一般玩家不用下載。

<details>
<summary><b>從原始碼執行（開發者）</b></summary>

原始碼方式**不會自動更新**，需要自己 `git pull`。

```powershell
git clone https://github.com/nobell001/YES-BD2.git
cd YES-BD2
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start.bat
```

遊戲不在預設位置時，啟動前先設定：

```powershell
$env:OK_BD2_LAUNCHER_PATH = "C:\Path\To\Browndust2Starter.exe"
$env:OK_BD2_GAME_PATH = "D:\Path\To\BrownDust II.exe"
```

依賴以 `pyproject.toml` 和 `uv.lock` 為準，`requirements*.txt` 由 uv 匯出，不要手改。

```powershell
.\scripts\run_checks.ps1 -Mode Focused -Tests tests.test_pvp_task   # 只跑受影響的測試
.\scripts\run_checks.ps1 -Mode Final                                # 提交前完整檢查
```

更多：[架構說明](docs/architecture.md) · [發布檢查清單](docs/release-checklist.md) · [PyAppify 發布流程](docs/pyappify-release-flow.md)

</details>

## 致謝

YES-BD2 基於 [GodRaymond233/ok-bd2](https://github.com/GodRaymond233/ok-bd2) 製作，框架和一鍵更新來自 [ok-script](https://github.com/ok-oldking/ok-script)。也謝謝：

- [BD2DB 圖鑑](https://browndust2-db.souseha.com/)：遊戲名稱與資料
- B站 [時樂淵](https://space.bilibili.com/14949646)：跑商售賣物品表
- [BetterGI](https://github.com/babalae/better-genshin-impact)、[ChildStream](https://github.com/mattxslv/childstream)：桌面分身的做法與畫面視窗
- [JZPPP/MaaBD2](https://github.com/JZPPP/MaaBD2)：地圖採集路線參考

工具「關於」頁有完整致謝；第三方依賴與素材見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 授權

- 程式碼以 [GPL-3.0](LICENSE) 發布（與 ok-bd2 相同）。轉發或發布修改版時，必須保留作者和授權說明，並提供完整原始碼；改過的版本要寫明已修改。也請附上本專案連結。
- 「YES-BD2」名稱、圖示和吉祥物用來識別本專案，不在 GPL-3.0 授權範圍內。未經同意，不得用來冒充官方、代表作者，或讓人誤以為收費版本與本專案有關。
- 作者沒有推出收費版，也沒有委託任何人販售、代理或提供付費啟用。
- 遊戲名稱、截圖、圖示與介面素材的權利屬於各自的權利方。

## ☕ 請作者喝杯咖啡

日常交給 YES-BD2，省下來的時間拿去玩更開心的。

用得順手的話，來愛發電給我充點電吧！💜

<a href="https://afdian.com/a/Hooooooocha"><img src="docs/images/zh-TW/sponsor.svg" alt="在愛發電支持我" height="48"></a>
