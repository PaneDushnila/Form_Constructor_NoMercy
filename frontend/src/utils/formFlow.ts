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

export function nextQuestionId(
  questions: Question[], flow: FormFlow, sourceId: string, value: AnswerValue | undefined,
): string | null {
  const index = questions.findIndex(question => question.id === sourceId)
  const step = stepFor(flow, sourceId)
  for (const rule of step.rules) {
    if (matches(rule, value)) return rule.target === 'end' ? null : rule.target
  }
  if (step.default_target != null) return step.default_target === 'end' ? null : step.default_target
  return questions[index + 1]?.id ?? null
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
  const reachable = new Set<string>()
  const stack = [questions[0].id]
  while (stack.length) {
    const id = stack.pop()!
    if (reachable.has(id)) continue
    reachable.add(id)
    const step = stepFor(flow, id)
    const index = positions.get(id)!
    const defaultTarget = step.default_target ?? questions[index + 1]?.id
    if (defaultTarget && defaultTarget !== 'end') stack.push(defaultTarget)
    for (const rule of step.rules) if (rule.target !== 'end') stack.push(rule.target)
  }
  if (reachable.size !== questions.length) problems.push('Некоторые вопросы недостижимы в графе')
  return problems
}
