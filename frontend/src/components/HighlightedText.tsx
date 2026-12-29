import { Fragment } from 'react'

interface HighlightedTextProps {
  text: string
  terms: string[]
}

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function HighlightedText({ text, terms }: HighlightedTextProps) {
  const cleaned = terms.filter((t) => t.trim().length >= 2).sort((a, b) => b.length - a.length)
  if (!cleaned.length) {
    return <>{text}</>
  }

  const pattern = new RegExp(`(${cleaned.map(escapeRegExp).join('|')})`, 'gi')
  const parts = text.split(pattern)
  const lowerTerms = new Set(cleaned.map((t) => t.toLowerCase()))

  return (
    <>
      {parts.map((part, idx) =>
        lowerTerms.has(part.toLowerCase()) ? (
          <mark key={idx} className="hl">
            {part}
          </mark>
        ) : (
          <Fragment key={idx}>{part}</Fragment>
        ),
      )}
    </>
  )
}
