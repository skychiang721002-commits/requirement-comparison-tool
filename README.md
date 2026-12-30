# 需求比對工具

使用者可利用本工具，比對客戶需求內文與資料庫需求內文的相似度。讓使用者可以參照高相似度需求當時的分類結果與問答內容。

## 功能特色

- **混合相似度比對（Hybrid Retrieval）**：結合 **`microsoft/harrier-oss-v1-270m`**（多語、32K 長度、MIT 授權）語意向量與 **BM25** 關鍵字比對，兼顧英文／法文／法英雙語語意理解與車規標準代號精準匹配。
- **歷史 SA 資料庫匯入**：支援上傳已分類的 `.xlsx` / `.csv`，自動對應 SA 分類欄位（`A_Category_SA`、`A_CategorySupport`、`A_ObjectType`、`A_ASIL`、`A_CySec`、`A_SystemFeature`、`A_Target_Doc`、`SA_Chinese`）與選填 Q&A 欄位，並可自動略過 `Heading` 列且保留章節上下文。
- **單筆即時比對**：輸入客戶需求內文，可即時調整 Top-K、語意／關鍵字權重、最低分數與分類篩選，結果卡片自動高亮重疊關鍵詞並展開對應 Q&A。
- **批次 Excel 比對與匯出**：直接上傳新客戶需求清單 Excel（如 B 欄 `Specification Analysis`），一鍵完成全表比對、在網頁檢視每列 Top-K 結果，並匯出排版完成的 `.xlsx` 報告。
- **SQLite 起步、PostgreSQL 就緒**：使用 SQLAlchemy 2.0 + Alembic，本機零設定即可跑；更換 `DATABASE_URL` 即可遷移至 PostgreSQL。

詳細架構說明請見 [docs/architecture.md](docs/architecture.md)；若需部署至**完全無網路的 Windows 10/11（免安裝 Python / Node.js 可攜版）**，請見 [docs/offline-deployment.md](docs/offline-deployment.md)。

## 專案結構

```text
requirement-comparison-tool/
├── backend/              # FastAPI + SQLAlchemy 2.0 + Alembic + Hybrid Retrieval
│   ├── app/
│   │   ├── api/v1/       # REST API 路由
│   │   ├── core/         # Pydantic Settings 設定
│   │   ├── db/           # ORM 模型與 Session
│   │   ├── schemas/      # Pydantic v2 DTO
│   │   └── services/     # 文字清理、Embedding、BM25/混合檢索、Excel 匯入匯出
│   ├── alembic/          # 資料庫遷移腳本
│   ├── tests/            # pytest 單元與整合測試
│   └── pyproject.toml
├── frontend/             # React + TypeScript + Vite (Vanilla CSS)
│   └── src/
│       ├── api/          # API Client
│       ├── components/   # 分數條、關鍵詞高亮、比對結果卡片
│       └── pages/        # 單筆比對、批次比對、需求資料庫、匯入管理
├── docs/architecture.md
├── sample_data/          # 完全合成的範例 CSV（不含任何真實客戶資料）
└── Makefile
```

## 快速開始

### 1. 環境需求

- Python 3.11+（建議使用 `uv` 或 `venv`）
- Node.js 20+ 與 `npm`

### 2. 啟動後端（Backend）

```bash
cd backend
cp .env.example .env

# 使用 uv（或改用 python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"）
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# 安裝真實語意模型支援（microsoft/harrier-oss-v1-270m）
uv pip install --python .venv/bin/python -e ".[embedding]"

# 執行資料庫遷移並啟動開發伺服器
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

> 若暫時只想在不下載模型的環境試跑流程，可在 `backend/.env` 將 `EMBEDDING_PROVIDER=mock`（使用零下載的確定性特徵雜湊向量器）。

### 3. 啟動前端（Frontend）

另開終端機：

```bash
cd frontend
npm install
npm run dev
```

開啟瀏覽器前往 `http://localhost:5173`，Vite 會自動將 `/api` 代理至後端 `http://127.0.0.1:8000`。

## 使用範例資料體驗

1. 前往 **「匯入 SA 資料庫」** 分頁，上傳 `sample_data/historical_sa_sample.csv`（此為合成範例資料），匯入歷史需求與 Q&A。
2. 前往 **「單筆比對」** 分頁，貼上英文或法文需求即可測試混合檢索與關鍵詞高亮。
3. 前往 **「批次 Excel 比對」** 分頁，上傳 `sample_data/incoming_customer_req_sample.csv`，即可檢視全表比對並下載 `.xlsx` 報告。

## 常用 API 端點

| 方法 | 路徑 | 說明 |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | 系統狀態、資料筆數與目前啟用模型 |
| `POST` | `/api/v1/compare` | 單筆混合相似度比對 |
| `POST` | `/api/v1/compare/batch` | 上傳客戶需求 Excel / CSV 進行批次比對（JSON） |
| `POST` | `/api/v1/compare/batch/export` | 批次比對並直接下載 `.xlsx` 報告 |
| `GET / POST` | `/api/v1/requirements` | 查詢／新增歷史需求 |
| `GET / PATCH / DELETE` | `/api/v1/requirements/{id}` | 檢視／更新／刪除單筆需求 |
| `GET` | `/api/v1/requirements/filters` | 取得專案、分類、物件類型、ASIL 篩選清單 |
| `POST / PATCH / DELETE` | `/api/v1/requirements/{id}/qa` | 管理一對多 Q&A 問答紀錄 |
| `POST` | `/api/v1/imports/preview` | 預覽 SA Excel / CSV 並自動偵測欄位對應 |
| `POST` | `/api/v1/imports/commit` | 寫入歷史需求、Q&A 與向量索引 |
| `GET` | `/api/v1/imports/template` | 下載 SA 匯入 Excel 範本 |
| `POST` | `/api/v1/index/rebuild` | 以目前設定的模型重建全部向量索引 |

## 測試與檢查

```bash
# 後端測試與 lint
make backend-test

# 前端型別檢查與建置
make frontend-build
```
