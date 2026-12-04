import { useState, type ReactNode } from 'react'
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Connection,
  type Edge,
  type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { FlowRule, FlowStep, FormFlow, Question, QuestionType } from '../api/types'
import { stepFor, updateStep } from '../utils/formFlow'
import QuestionEditor from './QuestionEditor'

const typeNames: Record<QuestionType, string> = {
  text: 'Текст',
  single_choice: 'Один вариант',
  multiple_choice: 'Несколько вариантов',
  rating: 'Оценка',
}

function conditionLabel(question: Question, rule: FlowRule): string {
  if (rule.kind === 'option') {
    return `Если «${question.options.find(option => option.id === rule.option_id)?.label || 'вариант'}»`
  }
  const operator = rule.kind === 'rating_eq' ? '=' : rule.kind === 'rating_gte' ? '≥' : '≤'
  return `Если оценка ${operator} ${rule.rating_value}`
}

export default function GraphEditor({
  questions,
  flow,
  readOnly,
  errors,
  onFlowChange,
  onQuestionChange,
  onRemoveQuestion,
  onMoveQuestion,
  onAddQuestion,
}: {
  questions: Question[]
  flow: FormFlow
  readOnly: boolean
  errors: (question: Question) => string[]
  onFlowChange: (flow: FormFlow) => void
  onQuestionChange: (question: Question) => void
  onRemoveQuestion: (id: string) => void
  onMoveQuestion: (index: number, direction: -1 | 1) => void
  onAddQuestion: () => string
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selectedQuestion = questions.find(question => question.id === selectedId) ?? questions[0]
  const selectedIndex = selectedQuestion ? questions.findIndex(question => question.id === selectedQuestion.id) : -1
  const selectedStep = selectedQuestion ? stepFor(flow, selectedQuestion.id) : null

  const nodes: Node[] = [
    { id: 'start', type: 'input', position: { x: 110, y: -125 }, data: { label: 'Начало опроса' }, draggable: false, connectable: false },
    ...questions.map((question, index): Node => ({
      id: question.id,
      position: flow.layout[question.id] ?? { x: 110, y: index * 140 },
      data: {
        label: (
          <div className="graph-node-label">
            <strong>#{index + 1} {question.title || 'Без названия'}</strong>
            <span>{typeNames[question.type]}{question.required ? ' · обязательный' : ''}</span>
          </div>
        ) as ReactNode,
      },
      selected: selectedQuestion?.id === question.id,
      className: errors(question).length ? 'graph-node-invalid' : undefined,
      style: { width: 185, padding: 10 },
    })),
    { id: 'end', type: 'output', position: { x: 110, y: questions.length * 140 }, data: { label: 'Завершение' }, draggable: false, connectable: false },
  ]
  const edges: Edge[] = []
  if (questions[0]) edges.push({ id: 'start-edge', source: 'start', target: questions[0].id, type: 'smoothstep' })
  questions.forEach((question, index) => {
    const step = stepFor(flow, question.id)
    const fallback = step.default_target ?? questions[index + 1]?.id ?? 'end'
    edges.push({
      id: `default-${question.id}`,
      source: question.id,
      target: fallback,
      label: 'Обычный переход',
      type: 'smoothstep',
      style: { stroke: '#aab4ca', strokeDasharray: '5 4' },
    })
    step.rules.forEach((rule, ruleIndex) => edges.push({
      id: rule.id,
      source: question.id,
      target: rule.target,
      label: `${ruleIndex + 1}. ${conditionLabel(question, rule)}`,
      type: 'smoothstep',
      style: { stroke: '#6156d9', strokeWidth: 2 },
      labelStyle: { fill: '#4d42c1', fontWeight: 700 },
    }))
  })

  function changeStep(changes: Partial<FlowStep>) {
    if (!selectedStep) return
    onFlowChange(updateStep(flow, { ...selectedStep, ...changes }))
  }

  function changeRule(ruleId: string, changes: Partial<FlowRule>) {
    if (!selectedStep) return
    changeStep({ rules: selectedStep.rules.map(rule => rule.id === ruleId ? { ...rule, ...changes } : rule) })
  }

  function addRule() {
    if (!selectedQuestion || !selectedStep) return
    const option = selectedQuestion.type === 'single_choice' || selectedQuestion.type === 'multiple_choice'
    const rule: FlowRule = {
      id: crypto.randomUUID(),
      kind: option ? 'option' : 'rating_eq',
      target: 'end',
      option_id: option ? selectedQuestion.options[0]?.id ?? null : null,
      rating_value: option ? null : selectedQuestion.rating_min ?? 1,
    }
    changeStep({ rules: [...selectedStep.rules, rule] })
  }

  function reorderRule(index: number, direction: -1 | 1) {
    if (!selectedStep) return
    const target = index + direction
    if (target < 0 || target >= selectedStep.rules.length) return
    const rules = [...selectedStep.rules]
    ;[rules[index], rules[target]] = [rules[target], rules[index]]
    changeStep({ rules })
  }

  function validConnection(connection: Connection | Edge) {
    const source = questions.findIndex(question => question.id === connection.source)
    const target = connection.target === 'end'
      ? questions.length
      : questions.findIndex(question => question.id === connection.target)
    return source >= 0 && target > source
  }

  function connect(connection: Connection) {
    if (readOnly || !validConnection(connection)) return
    const step = stepFor(flow, connection.source)
    onFlowChange(updateStep(flow, { ...step, default_target: connection.target }))
    setSelectedId(connection.source)
  }

  function targetOptions(includeImplicit = false) {
    return (
      <>
        {includeImplicit && <option value="">Следующий по порядку</option>}
        {questions.slice(selectedIndex + 1).map((question, index) => (
          <option value={question.id} key={question.id}>#{selectedIndex + index + 2} {question.title || 'Без названия'}</option>
        ))}
        <option value="end">Завершение</option>
      </>
    )
  }

  return (
    <div className="graph-editor">
      <div className="graph-canvas" aria-label="Граф опроса">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          fitView
          fitViewOptions={{ padding: 0.3 }}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          elementsSelectable
          edgesFocusable={false}
          deleteKeyCode={null}
          isValidConnection={validConnection}
          onConnect={connect}
          onNodeClick={(_, node) => {
            if (node.id !== 'start' && node.id !== 'end') setSelectedId(node.id)
          }}
          onNodeDragStop={(_, node) => {
            if (!readOnly && node.id !== 'start' && node.id !== 'end') {
              onFlowChange({ ...flow, layout: { ...flow.layout, [node.id]: node.position } })
            }
          }}
        >
          <Background color="#dfe3ec" />
          <Controls showInteractive={false} />
          <MiniMap nodeColor={node => node.id === 'start' || node.id === 'end' ? '#aab4ca' : '#6156d9'} />
        </ReactFlow>
      </div>
      <div className="graph-inspector">
        <p className="eyebrow">Настройки узла</p>
        {selectedQuestion && selectedStep ? (
          <>
            <label className="graph-question-select">
              Выбрать вопрос
              <select
                aria-label="Выбрать вопрос"
                value={selectedQuestion.id}
                onChange={event => setSelectedId(event.target.value)}
              >
                {questions.map((question, index) => (
                  <option value={question.id} key={question.id}>#{index + 1} {question.title || 'Без названия'}</option>
                ))}
              </select>
            </label>
            <QuestionEditor
              question={selectedQuestion}
              index={selectedIndex}
              readOnly={readOnly}
              errors={errors(selectedQuestion)}
              onChange={onQuestionChange}
              onRemove={() => onRemoveQuestion(selectedQuestion.id)}
              onMoveUp={() => onMoveQuestion(selectedIndex, -1)}
              onMoveDown={() => onMoveQuestion(selectedIndex, 1)}
              canMoveDown={selectedIndex < questions.length - 1}
            />
            <div className="graph-rules">
              <h3>Переходы после ответа</h3>
              <p className="muted">Правила проверяются сверху вниз. Если ни одно не подошло, действует обычный переход.</p>
              <label>
                Обычный переход
                <select
                  aria-label="Обычный переход"
                  value={selectedStep.default_target ?? ''}
                  disabled={readOnly}
                  onChange={event => changeStep({ default_target: event.target.value || null })}
                >
                  {targetOptions(true)}
                </select>
              </label>
              {(selectedQuestion.type === 'single_choice' || selectedQuestion.type === 'multiple_choice' || selectedQuestion.type === 'rating') && (
                <>
                  {selectedStep.rules.map((rule, index) => (
                    <div className="graph-rule" key={rule.id}>
                      <strong>Условие {index + 1}</strong>
                      {rule.kind === 'option' ? (
                        <label>
                          Если выбран вариант
                          <select
                            aria-label={`Вариант условия ${index + 1}`}
                            value={rule.option_id ?? ''}
                            disabled={readOnly}
                            onChange={event => changeRule(rule.id, { option_id: event.target.value })}
                          >
                            {selectedQuestion.options.map(option => <option value={option.id} key={option.id}>{option.label || 'Без названия'}</option>)}
                          </select>
                        </label>
                      ) : (
                        <div className="graph-condition">
                          <label>
                            Если оценка
                            <select
                              aria-label={`Сравнение оценки ${index + 1}`}
                              value={rule.kind}
                              disabled={readOnly}
                              onChange={event => changeRule(rule.id, { kind: event.target.value as FlowRule['kind'] })}
                            >
                              <option value="rating_eq">равна</option>
                              <option value="rating_gte">не меньше</option>
                              <option value="rating_lte">не больше</option>
                            </select>
                          </label>
                          <input
                            type="number"
                            aria-label={`Значение оценки ${index + 1}`}
                            min={selectedQuestion.rating_min ?? 0}
                            max={selectedQuestion.rating_max ?? 10}
                            value={rule.rating_value ?? ''}
                            disabled={readOnly}
                            onChange={event => changeRule(rule.id, { rating_value: Number(event.target.value) })}
                          />
                        </div>
                      )}
                      <label>
                        Перейти к
                        <select
                          aria-label={`Цель условия ${index + 1}`}
                          value={rule.target}
                          disabled={readOnly}
                          onChange={event => changeRule(rule.id, { target: event.target.value })}
                        >
                          {targetOptions()}
                        </select>
                      </label>
                      {!readOnly && (
                        <div className="graph-rule-actions">
                          <button type="button" className="button secondary compact" disabled={index === 0} onClick={() => reorderRule(index, -1)} aria-label={`Поднять условие ${index + 1}`}>↑</button>
                          <button type="button" className="button secondary compact" disabled={index === selectedStep.rules.length - 1} onClick={() => reorderRule(index, 1)} aria-label={`Опустить условие ${index + 1}`}>↓</button>
                          <button type="button" className="button danger compact" onClick={() => changeStep({ rules: selectedStep.rules.filter(item => item.id !== rule.id) })}>Удалить условие</button>
                        </div>
                      )}
                    </div>
                  ))}
                  {!readOnly && <button className="button secondary" type="button" onClick={addRule} disabled={selectedStep.rules.length >= 30 || (selectedQuestion.type !== 'rating' && !selectedQuestion.options.length)}>+ Добавить условие</button>}
                </>
              )}
            </div>
          </>
        ) : <p className="muted">Добавьте первый вопрос, чтобы построить граф.</p>}
        {!readOnly && questions.length < 100 && (
          <button className="add-question" type="button" onClick={() => setSelectedId(onAddQuestion())}>
            + Добавить вопрос
          </button>
        )}
      </div>
    </div>
  )
}
