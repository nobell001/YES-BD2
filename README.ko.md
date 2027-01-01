<p align="center">
  <img src="icons/icon.png" alt="YES-BD2" width="140">
</p>

<h1 align="center">YES-BD2</h1>

<p align="center"><b>도구를 열고 버튼 하나만 누르면 브라운더스트2 일일 콘텐츠가 끝납니다.</b><br><b>중국어 번체</b>·<b>간체</b> 게임을 지원하며, <b>영어</b>는 테스트 중입니다.</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <b>한국어</b>
</p>

<p align="center">
  <a href="https://github.com/nobell001/YES-BD2/releases/latest"><img src="https://img.shields.io/github/v/release/nobell001/YES-BD2?label=%EB%8B%A4%EC%9A%B4%EB%A1%9C%EB%93%9C&color=8b7fd6" alt="다운로드"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-8b7fd6" alt="Windows">
  <img src="https://img.shields.io/badge/1080p%20%7C%202K%20%7C%204K-8b7fd6" alt="1080p 2K 4K">
  <img src="https://img.shields.io/badge/%EA%B2%8C%EC%9E%84%20%EC%96%B8%EC%96%B4-%EC%A4%91%EA%B5%AD%EC%96%B4%20%EB%B2%88%EC%B2%B4%C2%B7%EA%B0%84%EC%B2%B4%20%7C%20%EC%98%81%EC%96%B4%20%ED%85%8C%EC%8A%A4%ED%8A%B8%20%EC%A4%91-8b7fd6" alt="게임 언어 중국어 번체·간체, 영어 테스트 중">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/GPL--3.0-8b7fd6" alt="GPL-3.0"></a>
</p>

> [!IMPORTANT]
> **플레이어는 [Releases](https://github.com/nobell001/YES-BD2/releases/latest)에서 `yes-bd2-win32-online-setup.exe`를 내려받아 설치하세요.** `Source code`와 초록색 **Code → Download ZIP**은 소스 코드이며 설치 파일이 아닙니다.
>
> **브라운더스트2 PC 버전(데스크톱 앱) 전용입니다.** 모바일과 에뮬레이터는 지원하지 않습니다.
>
> **게임 언어를 중국어 번체(繁體中文) 또는 중국어 간체(简体中文)로 설정해 주세요. 영어는 테스트 중입니다.** 도구는 게임 화면의 글자를 읽어서 동작하며, 한국어·일본어 게임은 아직 지원하지 않습니다. 자세한 내용은 [지원 언어](#지원-언어)를 보세요.

## 면책 조항

- **무료·오픈소스**: Python, 이미지 인식, OCR, UI 자동화를 배우기 위한 개인 프로젝트이며 비용이 들지 않습니다.
- **화면을 보고 마우스만 움직임**: 게임 메모리나 게임 파일을 읽거나 바꾸지 않습니다.
- **본인 책임**: 자동화 도구는 게임이나 플랫폼의 이용 약관을 위반할 수 있습니다. 계정 제한·정지·보상 회수의 위험은 사용자가 집니다.
- **비공식**: 브라운더스트2의 개발사, 운영사, 플랫폼과 아무런 관계가 없습니다.
- **유료 서비스 없음**: 제작자는 대리 진행, 스크립트 판매, 유료 대행을 하지 않습니다.

<p align="center"><img src="docs/images/ko/home.jpg" alt="오늘" width="820"></p>

## 기능

- **일일 일괄 실행**: 일일 정산(일괄 진행: 빠른 사냥·일괄 수령·단골 성석·무료 뽑기·콘텐츠 보상), 길드 출석, 거울전쟁, 이벤트 전투, 구원의 탑, 쓰지 않는 장비, 매일 재련, 친밀도 상담, GluTalk, 퀘스트 보상, 패스, 무료 다이아, 우편, 이벤트 보상을 버튼 하나로 순서대로. 주간 항목(종말의 서, 장비 제작, 주간 훔치기)도 포함되며, 그 주에 끝낸 항목은 건너뜁니다.
- **주간 파밍**: 스토리팩에서 흡수·소집·제압을 자동으로 쓰고, 한 주 분량을 매일 나눠서 진행.
- **주간 훔치기**: 스토리 1~8장에서 훔칠 수 있는 NPC에게 직접 걸어가, 훔치기 재능이 있는 캐릭터마다 매주 한 번씩 훔칩니다. 파밍하면서 지나가는 길에 훔치도록 설정할 수도 있습니다.
- **일일 교역 파밍**: 구매, 요리, 판매 달력에 따른 판매. 남길 수량은 직접 정합니다.
- **스토리 진행**: 스토리팩을 고르고 켜면 길 찾기, 대화, 상호작용, 스토리 건너뛰기를 하며 노멀·하드·베리 하드까지 진행합니다. 전투나 직접 해야 하는 단계에서는 멈춰서 알려 주고, 전투 전에 내 프리셋 파티로 자동으로 되돌리게 할 수도 있습니다. 게임이 다른 창에 가려져도 계속 진행합니다.
- **흥정 반복**: 상인에게 흥정하고 상점을 닫는 것을 설정한 횟수만큼 반복합니다. 아무것도 사지 않습니다.
- **탈로스 교본**: 이번 기간의 스테이지를 내장된 공략대로 자동 진행. 클리어한 스테이지는 건너뜁니다.
- **무한 뽑기**: 이벤트 기간의 특별 무한 뽑기에서 원하는 의상이나 SSR 장수가 나오면 멈춥니다. 구매는 직접 누르세요.
- **자동 낚시**: 낚시터를 고르면 던지기와 당기기를 알아서 합니다. 계속, 정한 시간만큼, 가방이 가득 찰 때까지 중에서 고를 수 있습니다. 가방이 차면 물고기를 팔고, 미끼와 더 좋은 낚싯대도 자동으로 살 수 있습니다(은화만 사용). '도감 자동 채우기'를 켜면 도감에 없는 물고기를 확인해 맞는 낚시터로 직접 갑니다.
- **강화 가루 제작**: N 장비, 강화 단계, 개수를 고르면 제작·강화·분해를 반복해 가루로 만듭니다. 만든 개수를 기억하므로 중간에 멈춰도 이어서 할 수 있습니다.
- **예약 시작**: 시간을 정해 두면 도구가 꺼져 있어도 스스로 켜서 일일 항목을 실행.
- **분신 데스크톱**: 게임이 별도 창의 독립된 데스크톱에서 실행되어 마우스와 키보드를 그대로 쓸 수 있습니다.
- **게임 화면에 실행 상태 표시**: 게임 위쪽에 지금 실행 중인 항목과 일시정지·정지 버튼을 표시. 클릭을 막지 않습니다.
- **오늘 리포트**: 오늘 무엇을 실행했는지, 무엇이 왜 실패했는지 한눈에.
- **여러 계정**: 최대 5개 계정을 차례로 실행.
- **문제 신고**: 멈췄을 때 '원클릭 GitHub 보고'를 누르면 로그와 그때의 화면을 ZIP 하나로 저장하고 브라우저에서 신고 페이지를 엽니다. 파일을 끌어다 놓기만 하면 됩니다.

## 특징

- **한 페이지로 끝**: '오늘'의 왼쪽에서 작업을 고르고 오른쪽에서 바로 설정합니다. 실행 중에는 진행 상황만 보여 줍니다. 연보라와 다크 두 가지 테마가 있습니다.
- **확실하지 않으면 누르지 않음**: 화면을 확실히 인식했을 때만 클릭합니다. 막히면 홈으로 돌아가거나 멈춥니다.
- **과금 없음**: 유료 스태미나, 다이아, 유료 아이템은 절대 건드리지 않습니다. 무료 횟수를 다 쓰면 멈춥니다.
- **지켜볼 필요 없음**: 끝나면 Windows 알림으로 알려 줍니다. WeChat(ServerChan)으로도 받을 수 있습니다.
- **자동 업데이트**: 실행할 때마다 새 버전을 확인하므로 다시 받을 필요가 없습니다.
- **1080p·2K·4K**: 16:9라면 모두 사용할 수 있습니다.
- **중국어 번체·간체 게임 지원, 영어 테스트 중**: 도구 화면 언어는 5가지 중에서 고를 수 있습니다.
- **기존 버전·독립 클라이언트 모두 지원**: 둘 다 설치되어 있으면 어느 쪽을 실행할지 고를 수 있습니다.

## 지원 언어

| 언어 | 게임 | 도구 화면 |
|---|---|---|
| 한국어 | — | ✅ |
| 중국어 번체 | ✅ | ✅ |
| 중국어 간체 | ✅ | ✅ |
| 영어 | 🧪 테스트 중 | ✅ |
| 일본어 | — | ✅ |

영어 게임은 v0.6.4부터 실행할 수 있습니다(일일 항목, 파밍, 교역 파밍 포함). 일부 화면은 아직 확인 중이니, 멈추면 '문제 신고'로 알려 주세요. 도구 화면 언어는 **설정 → 언어**에서 바꾸며, 다시 켜지 않아도 바로 바뀝니다.

## 3단계로 시작

1. [Releases](https://github.com/nobell001/YES-BD2/releases/latest)에서 **`yes-bd2-win32-online-setup.exe`**(약 5 MB)를 받아 설치합니다. 설치 중에 나머지를 내려받으므로 인터넷에 연결해 두세요. "Windows의 PC 보호" 창이 뜨면 **추가 정보 → 실행**을 누르세요(설치 파일에 코드 서명이 없어 새 버전에서는 이 경고가 나옵니다).
2. 게임 언어를 **중국어 번체** 또는 **중국어 간체**(영어는 테스트 중)로, 그래픽을 FHD로 설정합니다.
3. 도구를 열고 '오늘'에서 **시작**을 누릅니다. 게임이 꺼져 있으면 켤지 먼저 물어봅니다.

> 실행 중에도 PC를 쓰고 싶다면 '시작' 위에서 **분신 데스크톱**을 고른 뒤 '시작'을 누르세요(Windows Pro 필요, 처음 한 번 설정).

## 다른 화면

<table>
  <tr>
    <td><img src="docs/images/ko/trade.jpg" alt="교역 파밍"></td>
    <td><img src="docs/images/ko/map.jpg" alt="파밍"></td>
    <td><img src="docs/images/ko/gacha.jpg" alt="무한 뽑기"></td>
  </tr>
  <tr>
    <td align="center">교역 파밍: 사고, 만들고, 팔기</td>
    <td align="center">파밍: 한 주 진행 상황을 한눈에</td>
    <td align="center">무한 뽑기: 원하는 것이 나오면 멈춤</td>
  </tr>
  <tr>
    <td><img src="docs/images/ko/story.jpg" alt="스토리"></td>
    <td><img src="docs/images/ko/fishing.jpg" alt="자동 낚시"></td>
    <td><img src="docs/images/ko/powder.jpg" alt="강화 가루 제작"></td>
  </tr>
  <tr>
    <td align="center">스토리: 스토리팩만 고르면 끝까지</td>
    <td align="center">자동 낚시: 낚시터를 고르고 시작</td>
    <td align="center">강화 가루 제작: 장비와 개수만 선택</td>
  </tr>
</table>

## 실행 전 주의

- 화면 잠금, 화면 끄기, 절전 모드를 쓰지 말고 게임 창도 최소화하지 마세요.
- GPU 필터, 샤프닝, FPS 표시, 녹화 오버레이 등 화면 위에 겹치는 것은 끄세요.
- 일반 모드는 마우스를 사용하므로 실행 중에는 PC를 조작하지 마세요. 함께 쓰려면 분신 데스크톱을 사용하세요.
- 실행할 때마다 관리자 권한을 요청합니다(Windows가 한 번 묻습니다). "예"를 누르세요.

## 문제가 생기면

| 상황 | 해결 방법 |
|---|---|
| 게임을 찾지 못함 | 먼저 게임을 켜세요. 기본 위치가 아닌 곳에 설치했다면 아래 "소스로 실행"의 경로 설정을 참고하세요 |
| 화면을 인식하지 못함 | 게임 언어가 중국어 번체 또는 간체(영어는 테스트 중)인지, 16:9인지, 게임을 가리는 것이 없는지 확인하세요 |
| 특정 항목이 계속 실패함 | '보고서'에서 실패 원인을 확인한 뒤 '문제 신고'에서 '원클릭 GitHub 보고'를 누르세요 |

보고 파일에는 그때의 게임 화면이 들어 있어 게임 계정 정보가 보일 수 있으니 올리기 전에 확인하세요. GitHub 계정이 없으면 파일을 작성자에게 보내도 됩니다.

<details>
<summary><b>분신 데스크톱 설정 방법</b></summary>

분신 데스크톱은 게임을 별도의 독립된 데스크톱 창에서 실행하므로, PC를 그대로 쓸 수 있고 마우스와 키보드를 뺏기지 않습니다.

**필요한 것**

- Windows 10/11 Pro, Enterprise, Education. Home에서는 쓸 수 없습니다.
- Windows의 '원격 데스크톱 서비스'가 있고 사용 안 함이 아닐 것. 분신은 이 PC가 원격 데스크톱으로 자기 자신에 접속하는 방식이라, 최적화·경량화 도구나 경량화된 Windows에서는 자주 바뀌어 있습니다. 도구가 먼저 확인하며, 사용 안 함이면 '대신 켜기'를 누르면 됩니다(다른 PC는 접속할 수 없음).
- Windows 계정 비밀번호(Microsoft 계정이면 Microsoft 비밀번호). PIN은 안 됩니다.

**처음 한 번**

1. '오늘'에서 '분신 데스크톱'을 고르고 '시작' → '처음 설정'을 누르고, Windows 확인 창에서 '예'.
2. Microsoft 계정으로 Windows Hello 로그인만 허용한 PC라면 '대신 끄기'를 누르라고 안내합니다.
3. 다시 '시작' → '이동'을 누르고, Windows 확인 창에서 '예'.
4. 로그인 창에 Windows 계정 비밀번호(PIN 아님)를 입력하고 '내 자격 증명 기억'에 체크하면 다음부터는 입력하지 않아도 됩니다.
5. 분신 창이 열리면 게임과 일일 콘텐츠가 자동으로 시작되고, 진행 상황은 도구에서 봅니다. 최소화해도 계속 실행되며, X로 닫으면 분신이 끝나고 안의 게임과 도구도 함께 닫힙니다.

그만 쓰려면: 설정 → '분신 데스크톱 되돌리기' → '되돌리기'.

**자주 있는 문제**

| 상황 | 해결 방법 |
|---|---|
| 로그인 실패, 비밀번호가 틀림 | PIN이 아니라 계정 비밀번호 입력. Microsoft 계정은 Microsoft 비밀번호. Windows Hello만 허용이면 먼저 '대신 끄기' |
| '516' 또는 '서버에 대한 원격 액세스를 사용할 수 없음 / 원격 컴퓨터가 꺼져 있음' | 분신에 연결하지 못한 것이며 비밀번호 문제가 아닙니다. 순서대로: 도구를 다시 열고 다시 누르기 → PC 재시작 후 다시 시도(설정 직후에는 자주 필요) → 최적화·경량화 도구나 RDP Wrapper를 쓴 PC에서는 안 될 수 있습니다. 그래도 안 되면 `%LOCALAPPDATA%\bd2-auto\clone-desktop\viewer.log`을 첨부해 [Issues](https://github.com/nobell001/YES-BD2/issues)에 알려 주세요 |
| 분신 프로그램이 사라짐 | 백신이 삭제했을 수 있습니다: `%LOCALAPPDATA%\bd2-auto\clone-desktop`을 신뢰 목록에 추가하고 다시 '처음 설정' |
| PC가 종료되지 않음 | 먼저 X로 분신 창을 닫거나, 작업 관리자 → '사용자'에서 프로세스가 적은 같은 이름의 사용자를 로그아웃 |

</details>

## 어떤 파일을 받나요

| 파일 | 설명 |
|---|---|
| `yes-bd2-win32-online-setup.exe` | **이 파일을 고르세요**. 약 5 MB, 나머지는 설치 중에 내려받으며 보통 더 빠름 |
| `yes-bd2-win32-Full-setup.exe` | 오프라인용 전체 설치 파일, 용량이 큼. 설치 중에 인터넷을 쓸 수 없을 때만 |

GitHub가 자동으로 붙이는 `Source code` 압축 파일과 `yes-bd2-win32.zip`은 설치 파일이 아니므로 받지 않아도 됩니다.

<details>
<summary><b>소스로 실행(개발자용)</b></summary>

소스로 실행하면 **자동 업데이트되지 않습니다**. `git pull`로 직접 업데이트하세요.

```powershell
git clone https://github.com/nobell001/YES-BD2.git
cd YES-BD2
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\start.bat
```

게임이 기본 위치에 없으면 실행 전에 다음을 설정합니다.

```powershell
$env:OK_BD2_LAUNCHER_PATH = "C:\Path\To\Browndust2Starter.exe"
$env:OK_BD2_GAME_PATH = "D:\Path\To\BrownDust II.exe"
```

의존성은 `pyproject.toml`과 `uv.lock`이 기준이며, `requirements*.txt`는 uv로 내보낸 파일이니 직접 수정하지 마세요.

```powershell
.\scripts\run_checks.ps1 -Mode Focused -Tests tests.test_pvp_task   # 영향받는 테스트만
.\scripts\run_checks.ps1 -Mode Final                                # 커밋 전 전체 검사
```

자세한 내용(중국어): [아키텍처](docs/architecture.md) · [릴리스 체크리스트](docs/release-checklist.md) · [PyAppify 릴리스 과정](docs/pyappify-release-flow.md)

</details>

## 감사의 말

YES-BD2는 [GodRaymond233/ok-bd2](https://github.com/GodRaymond233/ok-bd2)를 바탕으로 만들었고, 프레임워크와 원클릭 업데이트는 [ok-script](https://github.com/ok-oldking/ok-script)에서 왔습니다. 다음 분들께도 감사드립니다.

- [BD2DB](https://browndust2-db.souseha.com/): 게임 내 명칭과 데이터
- bilibili의 [時樂淵](https://space.bilibili.com/14949646)님: 교역 파밍 판매표
- [BetterGI](https://github.com/babalae/better-genshin-impact), [ChildStream](https://github.com/mattxslv/childstream): 분신 데스크톱 방식과 화면 창
- [JZPPP/MaaBD2](https://github.com/JZPPP/MaaBD2): 맵 채집 경로 참고

도구의 "정보" 페이지에 모든 감사의 말이 있습니다. 서드파티 의존성과 소재는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 참고하세요.

## 라이선스

- 코드는 [GPL-3.0](LICENSE)(ok-bd2와 동일)으로 공개합니다. 재배포하거나 수정본을 공개할 때는 제작자와 라이선스 표시를 유지하고 전체 소스 코드를 제공해야 하며, 수정본에는 수정했다는 사실을 밝혀야 합니다. 이 프로젝트 링크도 함께 남겨 주세요.
- 「YES-BD2」 이름, 아이콘, 마스코트는 이 프로젝트를 식별하기 위한 것으로 GPL-3.0 허가 범위에 포함되지 않습니다. 허락 없이 공식이나 제작자를 사칭하거나, 유료 버전이 이 프로젝트와 관련 있는 것처럼 보이게 하는 데 사용할 수 없습니다.
- 제작자는 유료 버전을 내놓지 않았으며, 판매·대리·유료 활성화를 누구에게도 맡기지 않았습니다.
- 게임 이름, 스크린샷, 아이콘, UI 소재의 권리는 각 권리자에게 있습니다.

## ☕ 커피 한 잔 사 주기

일일 콘텐츠는 YES-BD2에 맡기고, 아낀 시간은 더 재미있는 데 쓰세요.

마음에 드셨다면 Afdian(爱发电)에서 응원해 주세요! 💜

<a href="https://afdian.com/a/Hooooooocha"><img src="docs/images/ko/sponsor.svg" alt="Afdian에서 후원하기" height="48"></a>
