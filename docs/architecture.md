# 需求比對工具架構設計

本文件說明 **需求比對工具（Requirement Comparison Tool）** 的整體架構、資料模型、混合檢索流程，以及從 SQLite 升級至 PostgreSQL (+ pgvector) 的建議路徑。

## 1. 系統架構

```mermaid
flowchart LR
    UI["React + TypeScript + Vite<br/>(Vanilla CSS)"] --> API["FastAPI REST API<br/>(/api/v1)"]
    API --> IMP["Excel / CSV Service<br/>(openpyxl / csv)"]
    API --> REQ["Requirement & Q&A Service"]
    API --> RET["Hybrid Retriever<br/>(Vector + BM25)"]
    RET --> EMB["EmbeddingProvider<br/>(microsoft/harrier-oss-v1-270m)"]
    RET --> BM25["BM25Okapi Scorer<br/>(rank-bm25)"]
    REQ --> DB[("SQLAlchemy 2.0 + Alembic<br/>SQLite / PostgreSQL")]
    IMP --> DB
    IMP --> RET
```

### 兩大核心工作流

1. **歷史 SA 資料庫匯入與維護**
   - 匯入已分類的歷史案子 Excel / CSV（如 `Specification Analysis`、`SA_Chinese`、`A_Category_SA`、`A_CategorySupport`、`A_ObjectType`、`A_ASIL`、`A_CySec`、`A_SystemFeature`、`A_Target_Doc` 與可選的 `QA_Question` / `QA_Answer`）。
   - 遇到 `Heading` 列時可自動略過不列入比對，並保留最近一個章節標題作為後續需求的 `section_heading` 上下文。
   - 支援在前端介面新增、編輯、刪除歷史需求與**一對多問答紀錄（Q&A）**。
2. **客戶新需求比對與報告匯出**
   - **單筆比對（Single Compare）**：貼上英文／法文需求內文，即時調整 Top-K、語意／BM25 權重與分類篩選，檢視高相似度歷史需求、分類結果、高亮關鍵字與 Q&A。
   - **批次 Excel 比對（Batch Compare & Export）**：上傳新客戶需求清單（如 `A_CustomerObjectID`、`Specification Analysis`、`A_ObjectType`），批次編碼查詢並一次比對全表，最後匯出含 Top-1 分數、歷史分類與 Q&A 摘要的 `.xlsx` 報告。

## 2. 混合比對引擎（Hybrid Retrieval）

車規與工程需求常見以下特徵：
- **多語混雜**：以英文為主，但常夾雜法文或法英雙語並列。
- **長條款**：少數需求超過 512 tokens。
- **工程代號與數值條件**：如 `B14 6860`、`SMT8.2`、`ASIL B`、`EEPROM`、`2560x1440`、`-40°C`。

因此採用雙通道混合檢索：

| 通道 | 實作 | 角色 |
| :--- | :--- | :--- |
| **語意向量（Semantic）** | `microsoft/harrier-oss-v1-270m`（640 維、32K tokens、多語、MIT） | 理解同義改寫與英法跨語語意 |
| **關鍵字（Lexical）** | `rank-bm25`（BM25Okapi）＋工程代號友善斷詞 | 精準捕捉標準編號、縮寫、電壓／溫度／解析度等數值條件 |

### Prompt 規範（Harrier-OSS-v1）

- **查詢端（新客戶需求）**：自動加上官方指令格式：
  ```text
  Instruct: Given a customer technical requirement, retrieve similar historical requirements with relevant classification and Q&A records.
  Query: <cleaned requirement text>
  ```
- **資料庫端（歷史需求）**：直接編碼內文，不加前綴。
- 向量皆經過 **L2 正規化**，並以 `float32` 二進位儲存。
- 預設融合權重為 `0.65 × Semantic + 0.35 × BM25`（可在介面與 API 請求中動態調整）。

### 文字正規化（不改動顯示原文）

- `normalize_for_indexing()` 會清理 `\t`、多餘換行，並修復 DOORS / PDF 複製造成的斷行斷字（如 `REQUIREME\nT` → `REQUIREMENT`），同時保留原始 `content` 供畫面展示與匯出。
- `tokenize_for_bm25()` 會保留工程代號、數字與常見縮寫（`sw`, `hw`, `me`, `ee`, `om`, `te`, `os`, `dc`, `ac`），移除一般英法停用詞。

## 3. 資料模型

- **`requirements`**：歷史需求主表，儲存來源專案、原始列號、`customer_object_id`、`section_heading`、原文與正規化內文、中文參考、SA 各項分類欄位與彈性 `extra_metadata` JSON。
- **`qa_items`**：與 `requirements` 為 `1:N` 關聯（`ON DELETE CASCADE`），儲存當時問答內容（`question`, `answer`, `asked_by`, `answered_by`, `status`, `notes`）。
- **`requirement_embeddings`**：與 `requirements` 為 `1:1` 關聯（`ON DELETE CASCADE`），與主表分離以便日後更換模型（如升級 `microsoft/harrier-oss-v1-0.6b`）並透過 `/api/v1/index/rebuild` 重建。
- **`import_batches`**：記錄每次 Excel / CSV 匯入批次與筆數統計。

## 4. 從 SQLite 升級至 PostgreSQL (+ pgvector)

1. 安裝選用套件：`pip install -e ".[postgres]"`
2. 在 `backend/.env` 修改連線字串：
   ```env
   DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/requirements
   ```
3. 執行遷移：
   ```bash
   cd backend && alembic upgrade head
   ```
4. 若資料量成長至數十萬筆以上，可將 `requirement_embeddings.vector_bytes` 擴充為 `pgvector` 的 `VECTOR(640)` 欄位並建立 HNSW 索引。

## 5. 測試與開發模式

設定 `EMBEDDING_PROVIDER=mock` 可啟用零下載的確定性特徵雜湊向量器（`HashEmbeddingProvider`），供自動化測試與免 GPU／免模型下載的快速開發驗證。正式環境請保持 `EMBEDDING_PROVIDER=sentence_transformers` 並安裝 `.[embedding]` extra。
