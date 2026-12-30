================================================================
  需求比對工具（Windows 10/11 64-bit CPU 完全離線免安裝版）
================================================================

【快速啟動】
1. 請將整個資料夾解壓縮到「不含中文與空白」的路徑，例如：
   C:\Tools\RequirementComparisonTool
2. 雙擊執行：start_offline.bat
3. 等待數秒後，瀏覽器會自動開啟：http://127.0.0.1:8000
4. 使用完畢後直接關閉黑色命令列視窗即可停止服務。

【特性說明】
- 免安裝 Python、免安裝 Node.js，不需系統管理員權限。
- 內建 CPU 版 PyTorch 與 microsoft/harrier-oss-v1-270m 模型，
  全程離線推論，資料不會離開這台電腦。
- 第一次比對或匯入大量需求時，模型載入記憶體約需數秒鐘，屬正常現象。

- 匯入與批次比對皆於背景執行並顯示即時進度條、預估剩餘時間與中止按鈕；
  若中途關閉或中止，已算好的向量會自動保留，可點擊「補算缺漏向量」繼續。

【資料備份與搬移】
- 所有歷史 SA 需求、分類、Q&A 與向量索引皆儲存在：
  backend\data\requirements.db
- 只要定期複製備份這個檔案，即可完整保存所有資料。
- 日後升級新版本程式時，只需覆蓋 backend\app\ 與 frontend_dist\
  （或使用 update_portable_code.ps1），即可保留 python\、models\ 與 backend\data\。

【效能微調（backend\.env）】
- EMBEDDING_BATCH_SIZE=8       （CPU 小批次計算，預設 8）
- EMBEDDING_MAX_SEQ_LENGTH=512 （避免極長表格造成 CPU 計算暴增，預設 512）

【常見問題】
Q1. 出現缺少 DLL（如 MSVCP140.dll / VCRUNTIME140.dll）？
    請先執行 redist\vc_redist.x64.exe 安裝 Microsoft Visual C++ 執行元件。

Q2. Port 8000 已被其他程式佔用？
    在 CMD 中輸入：
      set PORT=8080 && start_offline.bat

Q3. 更換或升級本地模型後需要重建索引？
    修改 backend\.env 中的 EMBEDDING_MODEL 路徑，再雙擊 rebuild_index_offline.bat。
