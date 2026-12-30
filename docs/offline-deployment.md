# 完全離線部署指南（Windows 10/11 64-bit CPU 免安裝可攜版）

本專案支援打包成**免安裝、零外網連線、單埠啟動**的 Windows 10/11 64-bit CPU 可攜式資料夾。目標離線電腦：
- **不需要安裝 Python**
- **不需要安裝 Node.js**
- **不需要管理員權限**（解壓即用）
- **資料 100% 留在本機**（無任何 Hugging Face / Google Fonts 外部請求）

---

## 打包架構與預估體積

| 項目 | 內容 | 預估大小 |
| :--- | :--- | :--- |
| `python/` | 官方嵌入式 Python 3.12.10（amd64）＋ CPU 版 PyTorch ＋ 後端套件 | ~850–1,050 MB |
| `models/harrier-oss-v1-270m/` | `microsoft/harrier-oss-v1-270m` 本地模型權重（無 symlink） | ~540 MB |
| `frontend_dist/` | 建置完成的 React 前端（純系統字體，無外部 CDN） | ~0.3 MB |
| `backend/` | FastAPI 後端與 SQLite 資料目錄（`backend/data/requirements.db`） | ~0.5 MB |
| `redist/` | Microsoft Visual C++ x64 轉散發安裝檔（備用） | ~25 MB |
| **總計** | 解壓後約 **1.4–1.8 GB**；`-CreateZip` 壓縮檔約 **0.9–1.2 GB** | — |

---

## 步驟一：在「有網路」的 Windows 10/11 電腦打包

這台有網路的電腦**不需要安裝 Git、Python 或 Node.js**（若找不到 `npm`，腳本會自動下載官方免安裝版 Node.js 22 到 `_cache` 目錄暫用，不會修改系統設定）。

下載最新程式碼 ZIP 並解壓縮後，在專案根目錄開啟 PowerShell 執行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\portable_win64\build_portable_win64.ps1 -CreateZip
```

腳本會自動完成：
1. 編譯前端（`frontend\dist`，未安裝 Node.js 時會自動下載免安裝版 `node-v22.14.0-win-x64.zip`）
2. 下載官方嵌入式 `python-3.12.10-embed-amd64.zip` 並設定 `python312._pth`
3. 安裝 **CPU-only PyTorch**（省下約 2.5 GB GPU/CUDA 套件體積）與 `sentence-transformers`、FastAPI 等套件
4. 呼叫 `scripts\download_model.py` 將 **`microsoft/harrier-oss-v1-270m`** 下載成實體檔案（避免 USB 複製時 symlink 失效）
5. 產生已預設 **`EMBEDDING_LOCAL_FILES_ONLY=true`** 與單埠前端託管的 `backend\.env`
6. 在 **`HF_HUB_OFFLINE=1`** 模式下自動執行離線自我測試（驗證模型推論與前端靜態託管）
7. 輸出隨身碟可直接帶走的壓縮檔：`dist_portable\RequirementComparisonTool-Portable-Win64.zip`

> **可選參數**
> - `-NodeVersion "22.14.0"`：指定未安裝 Node.js 時自動下載的免安裝版版本
> - `-ModelId "microsoft/harrier-oss-v1-0.6b"`：若離線機記憶體充裕（4 GB+）可改打包 0.6B 版本
> - `-SkipFrontendBuild`：若 `frontend\dist` 已建置完成，跳過 npm 建置
> - `-SkipVcRedist`：跳過下載 `vc_redist.x64.exe`

---

## 步驟二：在「完全無網路」的 Windows 10/11 電腦啟動

1. 透過隨身碟將 `RequirementComparisonTool-Portable-Win64.zip` 複製到離線電腦。
2. 解壓縮至**無中文與空白**的路徑，例如：`C:\Tools\RequirementComparisonTool`
3. 雙擊執行 **`start_offline.bat`**。
4. 系統會自動完成資料庫初始化、啟動單一服務並開啟瀏覽器前往 `http://127.0.0.1:8000`（右上角會顯示綠色 **`離線`** 標籤）。

> 若要在公司內網電腦中斷關閉服務，直接關閉黑色命令列視窗或按 `Ctrl+C` 即可。

---

## 資料備份與快速升級（免重抓 2 GB）

- **資料位置**：所有歷史需求、分類結果、Q&A 紀錄與向量索引皆存於 `backend\data\requirements.db`（已啟用 SQLite WAL 模式）。
- **備份**：定期複製該 `.db` 檔案即可完成全量備份。
- **快速更新程式碼（約 30 秒，保留 `python\`、`models\` 與 `backend\data\`）**：
  下載新版程式碼 ZIP 並解壓後，執行：
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\portable_win64\update_portable_code.ps1 -BundleDir "你的可攜版資料夾路徑"
  ```
  若可攜版資料夾已搬到離線電腦，只要把更新後的 `backend\app\`、`frontend_dist\` 與 `.bat` 檔案覆蓋到離線電腦相同位置即可（**不會影響資料庫與模型**）。

---

## CPU 效能與進度條說明

- 匯入歷史 SA、重建索引與批次 Excel 比對均為**背景非同步任務**：介面會顯示即時進度條、已完成筆數、耗時、預估剩餘時間（ETA）與**「中止任務」**按鈕；CMD 視窗也會同步印出進度。
- 向量計算會自動進行**文字去重 + 依長度排序動態分批 + 每批立即寫入 SQLite**，大幅降低 CPU padding 浪費；即使中途中止，已完成的向量也會保留，下次可點擊**「補算缺漏向量」**繼續。
- 批次比對完成後會快取結果，點擊**「立即匯出 Excel 報告」**無需重新計算。
- `backend\.env` 預設 CPU 最佳化參數（可視電腦記憶體調整）：
  - `EMBEDDING_BATCH_SIZE=8`
  - `EMBEDDING_MAX_SEQ_LENGTH=512`

---

## 常見問題

1. **啟動時出現缺少 DLL（如 `MSVCP140.dll`、`VCRUNTIME140.dll`）**  
   先執行資料夾內的 `redist\vc_redist.x64.exe` 安裝 Visual C++ 執行元件後再啟動。
2. **連接埠 8000 已被其他程式佔用**  
   在 CMD 執行：
   ```bat
   set PORT=8080 && start_offline.bat
   ```
3. **更換本地模型後要重算向量**  
   更新 `backend\.env` 的 `EMBEDDING_MODEL` 路徑，然後雙擊 **`rebuild_index_offline.bat`**。
4. **想預先確認離線電腦的 Excel 匯出報告欄位**  
   批次匯出 `.xlsx` 包含 3 個工作表：
   - `Comparison_Results`：原始客戶需求 + `Match Level`（High/Medium/Low 著色）+ Top-1 完整分類與 Q&A + Top-2/Top-3 快速參照
   - `All_TopK_Matches`：展開所有 Top-K 候選列
   - `Summary`：執行參數與相似度分布統計
