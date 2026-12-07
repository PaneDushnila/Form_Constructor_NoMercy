import type { AnswerValue } from '../components/QuestionInput'
import type { FlowRule, FlowStep, FormFlow, Question } from '../api/types'

export const emptyFlow = (): FormFlow => ({ steps: [], layout: {} })

export function stepFor(flow: FormFlow, source: string): FlowStep {
  return flow.steps.find(step => step.source === source) ?? { source, default_target: null, rules: [] }
}

export function updateStep(flow: FormFlow, step: FlowStep): FormFlow {
  return {
    ...flow,
    steps: flow.steps.some(item => item.source === step.source)
      ? flow.steps.map(item => item.source === step.source ? step : item)
      : [...flow.steps, step],
  }
}

export function reorderDefaultEdges(
  flow: FormFlow,
  questions: Question[],
  index: number,
  direction: -1 | 1,
): FormFlow {
  const otherIndex = index + direction
  if (otherIndex < 0 || otherIndex >= questions.length) return flow
  const knownIds = new Set(questions.map(question => question.id))
  const isSequential = flow.steps.every(step => knownIds.has(step.source) && !step.rules.length) &&
    questions.every((question, questionIndex) => {
      const step = flow.steps.find(item => item.source === question.id)
      if (questionIndex === questions.length - 1) {
        return !step || step.default_target == null || step.default_target === 'end'
      }
      return step?.default_target === questions[questionIndex + 1].id
    })
  // Conditional or manually disconnected paths have their own meaning. Only
  // the fully sequential graph can safely follow a new question order.
  if (!isSequential) return flow

  const terminalEndsExplicitly = stepFor(flow, questions[questions.length - 1].id).default_target === 'end'
  const reordered = [...questions]
  ;[reordered[index], reordered[otherIndex]] = [reordered[otherIndex], reordered[index]]
  return {
    ...flow,
    steps: [
      ...reordered.slice(0, -1).map((question, questionIndex): FlowStep => ({
        source: question.id,
        default_target: reordered[questionIndex + 1].id,
        rules: [],
      })),
      ...(terminalEndsExplicitly ? [{ source: reordered[reordered.length - 1].id, default_target: 'end', rules: [] }] : []),
    ],
  }
}

export function hasBackwardTransition(flow: FormFlow, questions: Question[]): boolean {
  const positions = new Map(questions.map((question, index) => [question.id, index]))
  return flow.steps.some(step => {
    const sourceIndex = positions.get(step.source)
    if (sourceIndex === undefined) return false
    return [step.default_target, ...step.rules.map(rule => rule.target)].some(target =>
      target != null && target !== 'end' && (positions.get(target) ?? -1) <= sourceIndex,
    )
  })
}

export function nextQuestionId(
  questions: Question[], flow: FormFlow, sourceId: string, value: AnswerValue | undefined,
): string | null {
  const step = stepFor(flow, sourceId)
  for (const rule of step.rules) {
    if (matches(rule, value)) return rule.target === 'end' ? null : rule.target
  }
  if (step.default_target != null) return step.default_target === 'end' ? null : step.default_target
  return null
}

function matches(rule: FlowRule, value: AnswerValue | undefined): boolean {
  if (rule.kind === 'option') {
    return Array.isArray(value)
      ? value.includes(rule.option_id ?? '')
      : typeof value === 'string' && value === rule.option_id
  }
  if (typeof value !== 'number' || rule.rating_value == null) return false
  if (rule.kind === 'rating_eq') return value === rule.rating_value
  if (rule.kind === 'rating_gte') return value >= rule.rating_value
  return value <= rule.rating_value
}

export function visibleQuestions(
  questions: Question[], flow: FormFlow, answers: Record<string, AnswerValue>,
): Question[] {
  const byId = new Map(questions.map(question => [question.id, question]))
  const visible: Question[] = []
  const visited = new Set<string>()
  let current: string | null = questions[0]?.id ?? null
  while (current && !visited.has(current)) {
    const question = byId.get(current)
    if (!question) break
    visible.push(question)
    visited.add(current)
    current = nextQuestionId(questions, flow, current, answers[current])
  }
  return visible
}

export function unreachableQuestions(questions: Question[], flow: FormFlow): Question[] {
  if (!questions.length) return []
  const reachable = new Set<string>()
  const stack = [questions[0].id]
  while (stack.length) {
    const id = stack.pop()!
    if (reachable.has(id)) continue
    reachable.add(id)
    const step = stepFor(flow, id)
    if (step.default_target && step.default_target !== 'end') stack.push(step.default_target)
    for (const rule of step.rules) if (rule.target !== 'end') stack.push(rule.target)
  }
  return questions.filter(question => !reachable.has(question.id))
}

export function flowProblems(flow: FormFlow, questions: Question[], requireReachable = false): string[] {
  const positions = new Map(questions.map((question, index) => [question.id, index]))
  const problems: string[] = []
  const sources = new Set<string>()
  const ruleIds = new Set<string>()
  for (const step of flow.steps) {
    const sourceIndex = positions.get(step.source)
    if (sourceIndex === undefined || sources.has(step.source)) {
      problems.push('Проверьте исходные вопросы переходов')
      continue
    }
    sources.add(step.source)
    const source = questions[sourceIndex]
    const targets = [step.default_target, ...step.rules.map(rule => rule.target)]
    if (targets.some(target => target != null && target !== 'end' && (positions.get(target) ?? -1) <= sourceIndex)) {
      problems.push(`Переход из вопроса №${sourceIndex + 1} должен вести к следующему вопросу или к завершению`)
    }
    const conditions = new Set<string>()
    for (const rule of step.rules) {
      if (ruleIds.has(rule.id)) problems.push('Условия графа должны иметь уникальные идентификаторы')
      ruleIds.add(rule.id)
      const condition = `${rule.kind}:${rule.kind === 'option' ? rule.option_id : rule.rating_value}`
      if (conditions.has(condition)) problems.push(`В вопросе №${sourceIndex + 1} повторяется условие перехода`)
      conditions.add(condition)
      if (rule.kind === 'option' &&
        (!['single_choice', 'multiple_choice'].includes(source.type) || !source.options.some(option => option.id === rule.option_id))) {
        problems.push(`Проверьте условие по варианту в вопросе №${sourceIndex + 1}`)
      }
      if (rule.kind !== 'option' &&
        (source.type !== 'rating' || rule.rating_value == null || !Number.isInteger(rule.rating_value) || rule.rating_value < (source.rating_min ?? 0) || rule.rating_value > (source.rating_max ?? 10))) {
        problems.push(`Проверьте условие оценки в вопросе №${sourceIndex + 1}`)
      }
    }
  }
  if (Object.keys(flow.layout).some(id => !positions.has(id))) {
    problems.push('Положение неизвестного вопроса в графе')
  }
  if (!requireReachable || problems.length || !questions.length) return problems
  if (unreachableQuestions(questions, flow).length) problems.push('Некоторые вопросы недостижимы в графе')
  return problems
}
