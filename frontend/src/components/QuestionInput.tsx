import type { Question } from '../api/types'

export type AnswerValue = string | string[] | number

export default function QuestionInput({
  question,
  value,
  onChange,
  disabled = false,
  errorId,
}: {
  question: Question
  value: AnswerValue | undefined
  onChange: (value: AnswerValue) => void
  disabled?: boolean
  errorId?: string
}) {
  if (question.type === 'text') {
    return (
      <textarea
        className="answer-textarea"
        maxLength={5000}
        placeholder="Ваш ответ"
        value={typeof value === 'string' ? value : ''}
        disabled={disabled}
        aria-label={question.title || 'Без названия'}
        aria-required={question.required}
        aria-invalid={Boolean(errorId)}
        aria-describedby={errorId}
        onChange={event => onChange(event.target.value)}
      />
    )
  }

  if (question.type === 'rating') {
    const minimum = question.rating_min ?? 1
    const maximum = question.rating_max ?? 5
    return (
      <div
        className="rating-input"
        role="radiogroup"
        aria-label={question.title}
        aria-required={question.required}
        aria-invalid={Boolean(errorId)}
        aria-describedby={errorId}
      >
        {Array.from({ length: maximum - minimum + 1 }, (_, index) => minimum + index).map(
          number => (
            <button
              key={number}
              type="button"
              className={value === number ? 'rating selected' : 'rating'}
              disabled={disabled}
              aria-pressed={value === number}
              onClick={() => onChange(number)}
            >
              {number}
            </button>
          ),
        )}
      </div>
    )
  }

  const isSingleChoice = question.type === 'single_choice'
  const selected = Array.isArray(value) ? value : []
  return (
    <div
      className={`choice-list ${isSingleChoice ? 'single-choice-list' : 'multiple-choice-list'}`}
      role={isSingleChoice ? 'radiogroup' : 'group'}
      aria-label={question.title}
      aria-invalid={Boolean(errorId)}
      aria-describedby={errorId}
      aria-required={isSingleChoice ? question.required : undefined}
    >
      <p className="choice-mode-hint">
        {isSingleChoice ? 'Выберите один вариант' : 'Можно выбрать несколько вариантов'}
      </p>
      {question.options.map(option => {
        const isSelected =
          question.type === 'single_choice'
            ? value === option.id
            : selected.includes(option.id)
        return (
          <label className={`choice ${isSelected ? 'selected' : ''}`} key={option.id}>
            <input
              type={question.type === 'single_choice' ? 'radio' : 'checkbox'}
              name={question.id}
              checked={isSelected}
              disabled={disabled}
              aria-invalid={Boolean(errorId)}
              aria-describedby={errorId}
              onChange={() => {
                if (question.type === 'single_choice') {
                  onChange(option.id)
                  return
                }
                onChange(
                  isSelected
                    ? selected.filter(id => id !== option.id)
                    : [...selected, option.id],
                )
              }}
            />
            <span className="choice-control" aria-hidden="true" />
            <span className="choice-label">{option.label}</span>
          </label>
        )
      })}
    </div>
  )
}
