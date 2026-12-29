import { useState } from 'react'
import type { MatchItem } from '../types/api'
import { HighlightedText } from './HighlightedText'
import { ScoreBadge } from './ScoreBadge'

interface MatchCardProps {
  match: MatchItem
  defaultExpandedQA?: boolean
}

export function MatchCard({ match, defaultExpandedQA = true }: MatchCardProps) {
  const { requirement: req, rank, score, semantic_score, lexical_score, matched_terms } = match
  const [qaOpen, setQaOpen] = useState(defaultExpandedQA)

  return (
    <article className="match-card">
      <div className="match-header">
        <div className="stack" style={{ gap: 6, flex: 1 }}>
          <div className="row" style={{ gap: 8 }}>
            <span className="rank-pill">#{rank}</span>
            <span className="badge badge-primary">{req.source_project}</span>
            {(req.customer_object_id || req.source_row_id) && (
              <span className="badge mono">
                {req.customer_object_id || req.source_row_id}
              </span>
            )}
            {req.category_sa && <span className="badge badge-success">{req.category_sa}</span>}
            {req.category_support && (
              <span className="badge">Support: {req.category_support}</span>
            )}
            {req.asil && req.asil.toLowerCase() !== 'not safety relevant' && (
              <span className="badge badge-danger">{req.asil}</span>
            )}
            {req.cysec && req.cysec.toLowerCase() === 'yes' && (
              <span className="badge badge-warning">CySec</span>
            )}
          </div>
          {req.section_heading && (
            <div className="req-heading">章節：{req.section_heading}</div>
          )}
        </div>
        <ScoreBadge
          score={score}
          semanticScore={semantic_score}
          lexicalScore={lexical_score}
        />
      </div>

      <div className="req-content">
        <HighlightedText text={req.content} terms={matched_terms} />
      </div>

      {req.content_zh && <div className="req-zh">{req.content_zh}</div>}

      <div className="row" style={{ marginTop: 10, gap: 6 }}>
        {req.object_type && <span className="badge">{req.object_type}</span>}
        {req.system_feature && (
          <span className="badge">
            Feature: {req.system_feature.replace(/\n+/g, ' / ')}
          </span>
        )}
        {req.target_doc && <span className="badge">Doc: {req.target_doc}</span>}
        {matched_terms.length > 0 && (
          <span style={{ fontSize: 11.5, color: 'var(--text-muted)', marginLeft: 'auto' }}>
            命中詞：{matched_terms.slice(0, 6).join(', ')}
          </span>
        )}
      </div>

      {req.qa_items.length > 0 && (
        <div className="qa-section">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setQaOpen((prev) => !prev)}
          >
            {qaOpen ? '收合' : '展開'} 歷史問答紀錄（{req.qa_items.length}）
          </button>
          {qaOpen && (
            <div>
              {req.qa_items.map((qa) => (
                <div key={qa.id} className="qa-item">
                  <div className="qa-q">Q：{qa.question}</div>
                  <div className="qa-a">A：{qa.answer || '（尚無回覆）'}</div>
                  {qa.notes && (
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 4 }}>
                      備註：{qa.notes}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </article>
  )
}
