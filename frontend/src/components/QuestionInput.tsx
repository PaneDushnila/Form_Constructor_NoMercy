import type { Question } from '../api/types'
export default function QuestionInput({ question, value, onChange }: { question: Question; value: unknown; onChange: (value: unknown) => void }) {
  if (question.type === 'text') return <textarea className="answer-textarea" placeholder="Ваш ответ" value={String(value ?? '')} onChange={e => onChange(e.target.value)} />
  if (question.type === 'rating') return <div className="rating-input">{Array.from({ length: (question.rating_max ?? 5) - (question.rating_min ?? 1) + 1 }, (_, i) => (question.rating_min ?? 1) + i).map(n => <button key={n} type="button" className={value === n ? 'rating selected' : 'rating'} onClick={() => onChange(n)}>{n}</button>)}</div>
  const selected = Array.isArray(value) ? value as string[] : []
  return <div className="choice-list">{question.options.map(option => <label className="choice" key={option.id}><input type={question.type === 'single_choice' ? 'radio' : 'checkbox'} name={question.id} checked={question.type === 'single_choice' ? value === option.id : selected.includes(option.id)} onChange={() => onChange(question.type === 'single_choice' ? option.id : selected.includes(option.id) ? selected.filter(id => id !== option.id) : [...selected, option.id])} /><span>{option.label}</span></label>)}</div>
}
