import type { Question, QuestionType } from '../api/types'

const labels: Record<QuestionType, string> = {
  text: 'Текст',
  single_choice: 'Один вариант',
  multiple_choice: 'Несколько вариантов',
  rating: 'Оценка',
}

const isChoice = (type: QuestionType) =>
  type === 'single_choice' || type === 'multiple_choice'
const MAX_OPTIONS = 30

export default function QuestionEditor({
  question,
  index,
  onChange,
  onRemove,
  onMoveUp,
  onMoveDown,
  canMoveDown = true,
  readOnly = false,
  errors = [],
}: {
  question: Question
  index: number
  onChange: (question: Question) => void
  onRemove: () => void
  onMoveUp: () => void
  onMoveDown: () => void
  canMoveDown?: boolean
  readOnly?: boolean
  errors?: string[]
}) {
  const patch = (changes: Partial<Question>) => onChange({ ...question, ...changes })
  const errorsId = `question-${question.id}-errors`

  function changeType(type: QuestionType) {
    const options =
      isChoice(type) && question.options.length === 0
        ? [
            { id: crypto.randomUUID(), label: '' },
            { id: crypto.randomUUID(), label: '' },
          ]
        : isChoice(type)
          ? question.options
          : []
    patch({
      type,
      options,
      rating_min: type === 'rating' ? 1 : null,
      rating_max: type === 'rating' ? 5 : null,
    })
  }

  return (
    <article
      className={`question-editor${errors.length ? ' has-errors' : ''}`}
      aria-label={`Вопрос ${index + 1}`}
      aria-describedby={errors.length ? errorsId : undefined}
    >
      <div className="question-editor-head">
        <span className="question-number">{String(index + 1).padStart(2, '0')}</span>
        <select
          value={question.type}
          disabled={readOnly}
          aria-label={`Тип вопроса ${index + 1}`}
          onChange={event => changeType(event.target.value as QuestionType)}
        >
          {Object.entries(labels).map(([value, label]) => (
            <option value={value} key={value}>
              {label}
            </option>
          ))}
        </select>
        {!readOnly && (
          <div className="question-order-actions">
            <button
              type="button"
              className="icon-button"
              onClick={onMoveUp}
              disabled={index === 0}
              aria-label="Переместить вопрос вверх"
              title="Переместить вверх"
            >
              ↑
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={onMoveDown}
              disabled={!canMoveDown}
              aria-label="Переместить вопрос вниз"
              title="Переместить вниз"
            >
              ↓
            </button>
            <button
              type="button"
              className="icon-button danger"
              onClick={onRemove}
              title="Удалить вопрос"
              aria-label="Удалить вопрос"
            >
              ×
            </button>
          </div>
        )}
      </div>

      <input
        className="question-title"
        value={question.title}
        maxLength={500}
        disabled={readOnly}
        placeholder="Напишите вопрос"
        onChange={event => patch({ title: event.target.value })}
      />

      <label className="switch-line">
        <input
          type="checkbox"
          checked={question.required}
          disabled={readOnly}
          onChange={event => patch({ required: event.target.checked })}
        />
        <span>Обязательный вопрос</span>
      </label>

      {isChoice(question.type) && (
        <div className="options-editor">
          {question.options.map((option, optionIndex) => (
            <div className="option-row" key={option.id}>
              <span
                className={`option-marker ${question.type === 'single_choice' ? 'radio-marker' : 'checkbox-marker'}`}
                aria-hidden="true"
              />
              <input
                value={option.label}
                maxLength={200}
                disabled={readOnly}
                placeholder={`Вариант ${optionIndex + 1}`}
                onChange={event =>
                  patch({
                    options: question.options.map(item =>
                      item.id === option.id
                        ? { ...item, label: event.target.value }
                        : item,
                    ),
                  })
                }
              />
              {!readOnly && (
                <button
                  type="button"
                  className="text-button"
                  onClick={() =>
                    patch({
                      options: question.options.filter(item => item.id !== option.id),
                    })
                  }
                >
                  Удалить
                </button>
              )}
            </div>
          ))}
          {!readOnly && (
            <button
              type="button"
              className="add-option"
              disabled={question.options.length >= MAX_OPTIONS}
              onClick={() =>
                patch({
                  options: [...question.options, { id: crypto.randomUUID(), label: '' }],
                })
              }
            >
              {question.options.length >= MAX_OPTIONS
                ? 'Достигнут лимит вариантов'
                : '+ Добавить вариант'}
            </button>
          )}
        </div>
      )}

      {question.type === 'rating' && (
        <div className="range-row">
          <label>
            От
            <input
              type="number"
              min="0"
              max="9"
              value={question.rating_min ?? 1}
              disabled={readOnly}
              onChange={event => patch({ rating_min: Number(event.target.value) })}
            />
          </label>
          <label>
            До
            <input
              type="number"
              min="1"
              max="10"
              value={question.rating_max ?? 5}
              disabled={readOnly}
              onChange={event => patch({ rating_max: Number(event.target.value) })}
            />
          </label>
        </div>
      )}
      {errors.length > 0 && (
        <div className="editor-validation" id={errorsId} role="alert">
          {errors.map(error => <p key={error}>{error}</p>)}
        </div>
      )}
    </article>
  )
}
