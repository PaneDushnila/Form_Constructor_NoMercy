import { useEffect, useRef, useState } from 'react'
import {
  Background,
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  getSmoothStepPath,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
  useUpdateNodeInternals,
  type Connection,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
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

const QUESTION_NODE_WIDTH = 250
const NODE_GAP = 190
const INPUT_HANDLE = 'input'
const DEFAULT_HANDLE = 'default'
const START_HANDLE = 'output'

function optionHandle(optionId: string): string {
  return `option:${optionId}`
}

function defaultEdgeId(questionId: string): string {
  return `default:${questionId}`
}

function conditionLabel(question: Question, rule: FlowRule): string {
  if (rule.kind === 'option') {
    return `Если «${question.options.find(option => option.id === rule.option_id)?.label || 'вариант'}»`
  }
  const operator = rule.kind === 'rating_eq' ? '=' : rule.kind === 'rating_gte' ? '≥' : '≤'
  return `Если оценка ${operator} ${rule.rating_value}`
}

type QuestionNodeData = {
  question: Question
  index: number
  invalid: boolean
  defaultConnected: boolean
  hasOptionConnections: boolean
  connectedOptionIds: string[]
}

type StartNodeData = {
  label: string
}

function QuestionGraphNode({ id, data, isConnectable }: NodeProps<Node<QuestionNodeData>>) {
  const isChoice = data.question.type === 'single_choice' || data.question.type === 'multiple_choice'
  const showDefaultHandle = !data.hasOptionConnections || data.defaultConnected
  const updateNodeInternals = useUpdateNodeInternals()

  useEffect(() => {
    updateNodeInternals(id)
  }, [id, data.question, showDefaultHandle, updateNodeInternals])

  return (
    <div className={`graph-question-node${data.invalid ? ' graph-node-invalid' : ''}${data.defaultConnected ? ' has-default-connection' : ''}${data.hasOptionConnections ? ' has-option-connections' : ''}`}>
      <Handle className="graph-input-handle" type="target" position={Position.Top} id={INPUT_HANDLE} isConnectable={isConnectable} isConnectableStart={false} />
      <div className="graph-node-main">
        <div className="graph-node-kicker">
          <span>Вопрос {String(data.index + 1).padStart(2, '0')}</span>
          {data.question.required && <span className="graph-required-dot" title="Обязательный вопрос">●</span>}
        </div>
        <strong className="graph-node-title">{data.question.title || 'Без названия'}</strong>
        <span className="graph-node-type">{typeNames[data.question.type]}</span>
      </div>
      {isChoice && (
        <div className="graph-choice-outputs nowheel" aria-label="Ответы" onScroll={() => updateNodeInternals(id)}>
          {data.question.options.map((option, index) => {
            const connected = data.connectedOptionIds.includes(option.id)
            return (
              <div className={`graph-choice-output${connected ? ' is-connected' : ''}${data.defaultConnected ? ' is-disabled' : ''}`} key={option.id}>
                <span title={option.label || undefined}>{option.label || `Вариант ${index + 1}`}</span>
                <Handle
                  className="graph-output-handle graph-choice-handle"
                  type="source"
                  position={Position.Bottom}
                  id={optionHandle(option.id)}
                  isConnectable={isConnectable && !data.defaultConnected}
                  isConnectableEnd={false}
                  aria-label={`Выход: ${option.label || `Вариант ${index + 1}`}`}
                />
              </div>
            )
          })}
        </div>
      )}
      {showDefaultHandle && (
        <div className={`graph-default-output${data.defaultConnected ? ' is-connected' : ''}`}>
          <span>default</span>
          <Handle
            className="graph-output-handle"
            type="source"
            position={Position.Bottom}
            id={DEFAULT_HANDLE}
            isConnectable={isConnectable && !data.hasOptionConnections}
            isConnectableEnd={false}
            aria-label="Выход default"
          />
        </div>
      )}
    </div>
  )
}

function StartGraphNode({ data }: NodeProps<Node<StartNodeData>>) {
  return (
    <div className="graph-special-node graph-start-node">
      <span className="graph-special-icon">▶</span>
      <strong>{data.label}</strong>
      <Handle className="graph-output-handle" type="source" position={Position.Bottom} id={START_HANDLE} isConnectable={false} />
    </div>
  )
}

type GraphEdgeData = {
  label: string
  canDisconnect: boolean
  onDisconnect: (edgeId: string) => void
}

type GraphEdge = Edge<GraphEdgeData, 'disconnectable'>

function DisconnectableEdge({
  id,
  data,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  style,
}: EdgeProps<GraphEdge>) {
  const [path, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
  })

  if (!data) return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />

  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />
      <EdgeLabelRenderer>
        <div
          className="graph-edge-label nodrag nopan"
          style={{ transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)` }}
        >
          <span>{data.label}</span>
          {data.canDisconnect && (
            <button
              type="button"
              className="graph-edge-disconnect nodrag nopan"
              aria-label={`Отсоединить связь ${data.label}`}
              title="Отсоединить связь"
              onClick={event => {
                event.preventDefault()
                event.stopPropagation()
                data.onDisconnect(id)
              }}
            >
              ×
            </button>
          )}
        </div>
      </EdgeLabelRenderer>
    </>
  )
}

const nodeTypes = {
  question: QuestionGraphNode,
  start: StartGraphNode,
}

const edgeTypes = {
  disconnectable: DisconnectableEdge,
}

function FitGraphOnReady() {
  const reactFlow = useReactFlow()
  const nodesInitialized = useNodesInitialized()
  const fitted = useRef(false)

  useEffect(() => {
    if (!nodesInitialized || fitted.current) return
    fitted.current = true
    void reactFlow.fitView({ padding: 0.25, duration: 0 })
  }, [nodesInitialized, reactFlow])

  return null
}

function defaultQuestionPosition(index: number) {
  return { x: 260, y: 150 + index * NODE_GAP }
}

function createNodes(
  questions: Question[],
  flow: FormFlow,
  selectedId: string | null,
  errors: (question: Question) => string[],
): Node[] {
  return [
    {
      id: 'start',
      type: 'start',
      position: { x: 260, y: -70 },
      data: { label: 'Начало опроса' },
      style: { width: 250 },
    },
    ...questions.map((question, index): Node => {
      const step = stepFor(flow, question.id)
      const connectedOptionIds = step.rules.flatMap(rule =>
        rule.kind === 'option' && rule.option_id && rule.target !== 'end' ? [rule.option_id] : [],
      )
      return {
        id: question.id,
        type: 'question',
        position: flow.layout[question.id] ?? defaultQuestionPosition(index),
        data: {
          question,
          index,
          invalid: errors(question).length > 0,
          defaultConnected: step.default_target != null && step.default_target !== 'end',
          hasOptionConnections: connectedOptionIds.length > 0,
          connectedOptionIds,
        },
        selected: selectedId === question.id,
        style: { width: QUESTION_NODE_WIDTH },
      }
    }),
  ]
}

function reconcileNodes(
  currentNodes: Node[],
  nextNodes: Node[],
  flow: FormFlow,
): Node[] {
  const currentById = new Map(currentNodes.map(node => [node.id, node]))
  return nextNodes.map(node => {
    const current = currentById.get(node.id)
    if (!current) return node

    return {
      ...node,
      // Question coordinates come from the persisted flow. The start node is
      // editor-only and retains its live position in this session.
      position: flow.layout[node.id] ?? current.position,
    }
  })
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
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(
    createNodes(questions, flow, selectedId, errors),
  )
  const selectedQuestion = questions.find(question => question.id === selectedId) ?? questions[0]
  const selectedIndex = selectedQuestion ? questions.findIndex(question => question.id === selectedQuestion.id) : -1
  const selectedStep = selectedQuestion ? stepFor(flow, selectedQuestion.id) : null

  useEffect(() => {
    const nextNodes = createNodes(questions, flow, selectedId, errors)
    setNodes(currentNodes => reconcileNodes(currentNodes, nextNodes, flow))
  }, [errors, flow, questions, selectedId, setNodes])

  function disconnectEdge(edgeId: string) {
    if (readOnly) return

    if (edgeId.startsWith('default:')) {
      const sourceId = edgeId.slice('default:'.length)
      const step = stepFor(flow, sourceId)
      if (step.default_target == null) return
      onFlowChange(updateStep(flow, { ...step, default_target: null }))
      setSelectedId(sourceId)
      return
    }

    const sourceQuestion = questions.find(question => stepFor(flow, question.id).rules.some(rule => rule.id === edgeId))
    if (!sourceQuestion) return
    const step = stepFor(flow, sourceQuestion.id)
    onFlowChange(updateStep(flow, {
      ...step,
      rules: step.rules.filter(rule => rule.id !== edgeId),
    }))
    setSelectedId(sourceQuestion.id)
  }

  const edges: Edge[] = []
  if (questions[0]) {
    edges.push({
      id: 'start-edge',
      source: 'start',
      target: questions[0].id,
      sourceHandle: START_HANDLE,
      targetHandle: INPUT_HANDLE,
      type: 'smoothstep',
      markerEnd: { type: MarkerType.ArrowClosed },
      selectable: false,
    })
  }
  questions.forEach(question => {
    const step = stepFor(flow, question.id)
    if (step.default_target != null && step.default_target !== 'end' && questions.some(item => item.id === step.default_target)) {
      const edgeId = defaultEdgeId(question.id)
      edges.push({
        id: edgeId,
        source: question.id,
        target: step.default_target,
        sourceHandle: DEFAULT_HANDLE,
        targetHandle: INPUT_HANDLE,
        type: 'disconnectable',
        data: { label: 'default', canDisconnect: !readOnly, onDisconnect: disconnectEdge },
        markerEnd: { type: MarkerType.ArrowClosed },
        style: { stroke: '#aab4ca', strokeDasharray: '5 4' },
      })
    }
    step.rules.forEach((rule, ruleIndex) => {
      if (rule.target === 'end' || !questions.some(item => item.id === rule.target)) return
      edges.push({
        id: rule.id,
        source: question.id,
        target: rule.target,
        sourceHandle: rule.kind === 'option' && rule.option_id ? optionHandle(rule.option_id) : DEFAULT_HANDLE,
        targetHandle: INPUT_HANDLE,
        type: 'disconnectable',
        data: { label: `${ruleIndex + 1}. ${conditionLabel(question, rule)}`, canDisconnect: !readOnly, onDisconnect: disconnectEdge },
        markerEnd: { type: MarkerType.ArrowClosed },
        style: { stroke: '#6156d9', strokeWidth: 2 },
      })
    })
  })

  function updateQuestionStep(question: Question, step: FlowStep) {
    const optionRules = step.rules.filter(rule => rule.kind === 'option')
    const target = optionRules[0]?.target
    const canCollapse = target && target !== 'end' &&
      optionRules.every(rule => rule.target === target) &&
      question.options.every(option => optionRules.some(rule => rule.option_id === option.id))
    onFlowChange(updateStep(flow, canCollapse ? {
      ...step,
      default_target: target,
      rules: step.rules.filter(rule => rule.kind !== 'option'),
    } : step))
  }

  function changeStep(changes: Partial<FlowStep>) {
    if (!selectedStep || !selectedQuestion) return
    updateQuestionStep(selectedQuestion, { ...selectedStep, ...changes })
  }

  function changeRule(ruleId: string, changes: Partial<FlowRule>) {
    if (!selectedStep) return
    changeStep({ rules: selectedStep.rules.map(rule => rule.id === ruleId ? { ...rule, ...changes } : rule) })
  }

  function addRule() {
    if (!selectedQuestion || !selectedStep) return
    if (selectedQuestion.type !== 'rating') return
    const rule: FlowRule = {
      id: crypto.randomUUID(),
      kind: 'rating_eq',
      target: 'end',
      rating_value: selectedQuestion.rating_min ?? 1,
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
    if (readOnly || connection.targetHandle !== INPUT_HANDLE) return false
    const sourceIndex = questions.findIndex(question => question.id === connection.source)
    const targetIndex = questions.findIndex(question => question.id === connection.target)
    if (sourceIndex < 0 || targetIndex <= sourceIndex) return false

    const sourceQuestion = questions[sourceIndex]
    const step = stepFor(flow, connection.source)
    const hasDefault = step.default_target != null && step.default_target !== 'end'
    if (connection.sourceHandle === DEFAULT_HANDLE) {
      return !step.rules.some(rule => rule.kind === 'option' && rule.target !== 'end')
    }
    return !hasDefault && sourceQuestion.options.some(option => optionHandle(option.id) === connection.sourceHandle)
  }

  function connect(connection: Connection) {
    if (!validConnection(connection)) return
    const step = stepFor(flow, connection.source)
    const sourceQuestion = questions.find(question => question.id === connection.source)
    if (!sourceQuestion) return

    const optionId = connection.sourceHandle?.startsWith('option:')
      ? connection.sourceHandle.slice('option:'.length)
      : null
    if (optionId) {
      const existing = step.rules.find(rule => rule.kind === 'option' && rule.option_id === optionId)
      const rules = existing
        ? step.rules.map(rule => rule.id === existing.id ? { ...rule, target: connection.target } : rule)
        : [...step.rules, {
            id: crypto.randomUUID(),
            kind: 'option' as const,
            target: connection.target,
            option_id: optionId,
            rating_value: null,
          }]
      updateQuestionStep(sourceQuestion, { ...step, rules })
    } else {
      onFlowChange(updateStep(flow, {
        ...step,
        default_target: connection.target,
        rules: step.rules.filter(rule => rule.kind !== 'option'),
      }))
    }
    setSelectedId(connection.source)
  }

  function targetOptions() {
    return (
      <>
        {questions.slice(selectedIndex + 1).map((question, index) => (
          <option value={question.id} key={question.id}>#{selectedIndex + index + 2} {question.title || 'Без названия'}</option>
        ))}
        <option value="end">Завершение</option>
      </>
    )
  }

  const addQuestionButton = !readOnly && questions.length < 100 ? (
    <button className="add-question graph-add-question" type="button" onClick={() => setSelectedId(onAddQuestion())}>
      + Добавить вопрос
    </button>
  ) : null

  return (
    <div className="graph-editor">
      <div className="graph-canvas" aria-label="Граф опроса">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          nodesDraggable={!readOnly}
          nodesConnectable={!readOnly}
          elementsSelectable
          edgesFocusable={false}
          edgesReconnectable={false}
          deleteKeyCode={null}
          panOnDrag={false}
          selectionOnDrag={false}
          connectOnClick={false}
          nodeDragThreshold={2}
          paneDragThreshold={8}
          isValidConnection={validConnection}
          onConnect={connect}
          onNodesChange={onNodesChange}
          onNodeClick={(_, node) => {
            if (node.id !== 'start') setSelectedId(node.id)
          }}
          onNodeDragStop={(_, node) => {
            if (!readOnly && questions.some(question => question.id === node.id)) {
              onFlowChange({ ...flow, layout: { ...flow.layout, [node.id]: node.position } })
            }
          }}
        >
          <Background color="#dfe3ec" gap={24} size={1} />
          <Controls showInteractive={false} />
          <MiniMap nodeColor={node => node.id === 'start' ? '#aab4ca' : '#6156d9'} />
          <FitGraphOnReady />
        </ReactFlow>
        <div className="graph-canvas-hint">Перетаскивайте ноды за край · соединяйте точки</div>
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
            {addQuestionButton}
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
              <h3>Условия переходов</h3>
              <p className="muted">Тяните связь от <code>default</code> или ответа к входу другого вопроса. Если подходящей связи нет, опрос завершается.</p>
              {!readOnly && selectedStep.default_target && selectedStep.default_target !== 'end' && (
                <button type="button" className="button secondary compact" onClick={() => disconnectEdge(defaultEdgeId(selectedStep.source))}>
                  Удалить переход default
                </button>
              )}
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
                            {selectedQuestion.options.map(option => <option value={option.id} key={option.id} disabled={selectedStep.rules.some(other => other.id !== rule.id && other.option_id === option.id)}>{option.label || 'Без названия'}</option>)}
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
                  {!readOnly && selectedQuestion.type === 'rating' && <button className="button secondary" type="button" onClick={addRule} disabled={selectedStep.rules.length >= 30}>+ Добавить условие</button>}
                </>
              )}
            </div>
          </>
        ) : (
          <>
            {addQuestionButton}
            <p className="muted graph-empty-state">Добавьте первый вопрос, чтобы построить граф.</p>
          </>
        )}
      </div>
    </div>
  )
}
