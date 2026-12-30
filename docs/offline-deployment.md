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

## 資料備份與版本升級

- **資料位置**：所有歷史需求、分類結果、Q&A 紀錄與向量索引皆存於 `backend\data\requirements.db`。
- **備份**：定期複製該 `.db` 檔案即可完成全量備份。
- **升級**：解壓縮新版可攜包後，將舊版的 `backend\data\requirements.db` 覆蓋進新版相同位置，重新雙擊 `start_offline.bat` 即可自動執行 Alembic 遷移並保留全部資料。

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
