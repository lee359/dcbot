# 家屬照護查詢 Discord Bot

透過 Discord 斜線指令，讓家屬用中文查詢 Firestore 中的今日狀態與近期紀錄。Flask 後端負責判斷查詢意圖並讀取資料；遇到不明確的問題時，Bot 會請使用者選擇查詢今日狀態或歷史紀錄。

> 本專案目前以 Firestore `monitor` collection 和 `createAt` 時間戳記為查詢依據。Firestore 文件若沒有 `createAt`，系統無法判斷資料日期或排序歷史紀錄。

## 目錄

- [功能](#功能)
- [系統架構](#系統架構)
- [需求](#需求)
- [安裝與設定](#安裝與設定)
- [啟動](#啟動)
- [使用方式](#使用方式)
- [Firestore 資料格式](#firestore-資料格式)
- [本機 Flask API](#本機-flask-api)
- [專案結構](#專案結構)
- [常見問題](#常見問題)
- [安全注意事項](#安全注意事項)

## 功能

- Discord `/family_query` 斜線指令接收中文問題。
- 使用本機訓練的字元 n-gram 樸素貝氏分類器判斷意圖：今日狀態、歷史紀錄或不確定。
- 今日狀態查詢台北時間當日最新一筆資料。
- 歷史查詢回傳最近五筆資料。
- 意圖不明時提供「今日狀態」與「歷史紀錄」按鈕。
- 查詢結果以 Discord ephemeral 回覆，只有發問者可見。
- Flask 僅綁定 `127.0.0.1`，由 Bot 在同一個程式中啟動。

分類器使用 `backend.py` 內的範例問句訓練，不呼叫外部 LLM，也不需要 AI API 金鑰。可依家屬實際用語擴充訓練問句。

## 系統架構

```mermaid
flowchart TD
    A[家屬輸入中文問題] --> B[Discord /family_query]
    B --> C[link.py]
    C --> D[本機 Flask POST /query]
    D --> E{Naive Bayes 意圖分類}
    E -->|今日狀態| F[讀取 monitor 今日資料]
    E -->|歷史紀錄| G[讀取 monitor 最近五筆]
    E -->|不確定| H[顯示今日狀態 / 歷史紀錄選項]
    H --> D
    F --> I[Firestore]
    G --> I
    I --> J[Discord 私人回覆]
```

## 需求

- Python 3.10 或更新版本
- Discord Application 與 Bot Token
- Firebase 專案，已啟用 Cloud Firestore
- 有 Firestore 讀取權限的 Google Cloud 服務帳戶金鑰

## 安裝與設定

以下指令以 Windows PowerShell 為例，並假設目前工作目錄是專案資料夾。

### 1. 建立並啟用虛擬環境

```powershell
py -m venv botenv
.\botenv\Scripts\Activate.ps1
```

### 2. 安裝套件

```powershell
python -m pip install -r requirements.txt
```

`tzdata` 用來在 Windows 提供 `Asia/Taipei` 時區資料。

### 3. 設定 Discord Bot

1. 在 Discord Developer Portal 建立 Application 和 Bot。
2. 邀請 Bot 到 Discord 伺服器，至少啟用 `bot` 與 `applications.commands` scope。
3. 在專案根目錄建立 `token.txt`，內容只放 Discord Bot Token 一行。

`token.txt` 已列入 `.gitignore`。不要將 Token 寫入程式碼或提交到 Git。

### 4. 設定 Firebase 憑證

在 Google Cloud Console 為服務帳戶授予 Firestore 所需的讀取權限，並將 JSON 金鑰存放在專案目錄以外的安全位置。此範例使用 `GOOGLE_APPLICATION_CREDENTIALS` 讀取金鑰路徑。

在啟動 Bot 的同一個 PowerShell 視窗設定環境變數：

```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\安全存放位置\service-account.json"
```

確認路徑存在：

```powershell
Test-Path $env:GOOGLE_APPLICATION_CREDENTIALS
```

輸出 `True` 才代表該路徑存在。此環境變數只在目前 PowerShell 視窗有效；關閉視窗後要重新設定。

## 啟動

在已啟用 `botenv`、已設定 Firebase 憑證，且 `token.txt` 已建立的同一個 PowerShell 視窗執行：

```powershell
python link.py
```

Bot 啟動後會同步 Discord 斜線指令，並在本機 `127.0.0.1:5000` 啟動 Flask 後端。第一次同步後若 Discord 尚未顯示 `/family_query`，稍候再查看指令清單。

## 使用方式

在 Discord 輸入 `/family_query`，再填入 `question`：

| 問題範例 | 預期處理 |
|---|---|
| `今天家人狀態如何？` | 查詢台北時間今日最新紀錄 |
| `請查最近幾天的紀錄` | 回傳最近五筆歷史資料 |
| `幫我查一下` | 顯示「今日狀態」和「歷史紀錄」按鈕 |

## Firestore 資料格式

建立 `monitor` collection，每筆文件至少應包含 `createAt`。每次感測資料寫入時新增一筆文件，以保留可查詢的歷史紀錄。

| 欄位 | Firestore 型別 | 必要性 | 說明 |
|---|---|---|---|
| `createAt` | Timestamp | 必要 | 建立時間；以此判斷今日資料並由新到舊排序 |
| `device` | String | 建議 | 感測裝置名稱或 ID |
| `weight` | Number | 依裝置 | 體重資料 |
| `humidity` | Number | 依裝置 | 濕度資料 |
| `temperature` | Number | 依裝置 | 溫度資料 |

範例文件：

```text
monitor
└── 自動產生的文件 ID
    ├── createAt: 2026-12-07T10:30:00+08:00  (Timestamp)
    ├── device: "scale-01"                    (String)
    └── weight: 62.5                            (Number)
```

在 Firebase Console 手動新增資料時，`createAt` 請選 Timestamp 型別，不要存成一般文字。若文件只有 `weight` 而沒有 `createAt`，Bot 會提示無法確認日期或排序歷史。

## 本機 Flask API

Flask 只監聽 loopback 位址，不會直接公開到網際網路。

### `GET /health`

回傳後端健康狀態：

```json
{"status": "ok"}
```

### `POST /query`

請求範例：

```json
{"question": "今天家人狀態如何？"}
```

當意圖不明時，回傳 `intent: "unclear"`，由 Discord Bot 顯示查詢選項。按鈕選擇會以 `intent: "today"` 或 `intent: "history"` 再次呼叫後端。

## 專案結構

```text
.
├── backend.py       # Flask API、問句分類器、Firestore 查詢
├── link.py          # Discord 斜線指令與 Flask 啟動
├── requirements.txt # Python 套件清單
├── token.txt        # 本機 Discord Token，不提交到 Git
└── README.md
```

## 常見問題

### `DefaultCredentialsError`

確認 `GOOGLE_APPLICATION_CREDENTIALS` 在啟動 Bot 的同一個 PowerShell 視窗設定，並用 `Test-Path` 確認 JSON 檔案路徑正確。

### `PERMISSION_DENIED: Missing or insufficient permissions`

確認服務帳戶屬於正確的 Firebase 專案，並在該專案獲得 Firestore 讀取權限。Admin SDK 使用 IAM 權限，不使用一般用戶端 Firestore Security Rules。

### Bot 說沒有資料或缺少 `createAt`

確認 collection 名稱是 `monitor`，並確認每筆文件都有 Timestamp 型別的 `createAt`。今日查詢只會回傳台北時間當日的紀錄；歷史查詢最多顯示五筆。

### `ZoneInfoNotFoundError: Asia/Taipei`

在虛擬環境啟用時安裝專案依賴：

```powershell
python -m pip install -r requirements.txt
```

## 安全注意事項

- Discord Token 和服務帳戶 JSON 金鑰都是機密，請勿提交到 GitHub、貼到 Discord 或分享在聊天中。
- Firebase Admin SDK 是伺服器端 SDK，依服務帳戶 IAM 權限存取資料；不要對服務帳戶授予 Owner 或不必要的寫入權限。
- 查詢結果包含家人資料，請只將 Bot 邀請到授權的伺服器，並限制哪些成員能使用相關斜線指令。
- Flask 目前使用本機開發伺服器，適合課堂或本機展示。正式部署時應改用正式 WSGI 伺服器和安全的憑證管理方式。

## 參考

本 README 的章節安排參考了 [discord.py](https://github.com/Rapptz/discord.py) 的安裝、文件與使用資訊，以及 [Firebase Admin Python SDK](https://github.com/firebase/firebase-admin-python) 的 Overview、Installation、Contributing、Documentation 與 License 分區；內容依本專案功能重新撰寫。
