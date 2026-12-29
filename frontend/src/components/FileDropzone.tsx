import { useRef, useState } from 'react'

interface FileDropzoneProps {
  id: string
  accept?: string
  file: File | null
  hint?: string
  onFileSelect: (file: File | null) => void
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function FileDropzone({
  id,
  accept = '.xlsx,.xlsm,.csv',
  file,
  hint,
  onFileSelect,
}: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragging(false)
    const dropped = e.dataTransfer.files?.[0] || null
    if (dropped) {
      onFileSelect(dropped)
    }
  }

  return (
    <div
      className={`dropzone-box ${dragging ? 'dragging' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          inputRef.current?.click()
        }
      }}
    >
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept={accept}
        style={{ display: 'none' }}
        onChange={(e) => {
          const picked = e.target.files?.[0] || null
          onFileSelect(picked)
          e.target.value = ''
        }}
      />

      {file ? (
        <div
          className="file-selected-pill"
          onClick={(e) => e.stopPropagation()}
        >
          <span className="mono" style={{ fontWeight: 600 }}>
            {file.name}
          </span>
          <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>
            {formatSize(file.size)}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onFileSelect(null)}
          >
            清除
          </button>
        </div>
      ) : (
        <>
          <div style={{ fontWeight: 600, color: 'var(--text)' }}>
            拖曳 Excel / CSV 檔案至此，或點選選擇檔案
          </div>
          {hint && (
            <p style={{ marginTop: 6, fontSize: 12.5, color: 'var(--text-muted)' }}>
              {hint}
            </p>
          )}
        </>
      )}
    </div>
  )
}
